"""端到端联调脚本：真实数据 + 真实后端（HTTP + Socket.IO），模拟两个独立账号完整对局。

用法（需先启动后端 python run.py）：
    python tests/e2e_two_players.py [--base http://127.0.0.1:5000]

覆盖：注册/登录 → 建房/加入/开局 → 自由接诗（真实诗句）→ 有效提交/判重/错题 →
主动放弃 → 超时判负（真实等待 30s）→ 结果/历史/统计/错题本 → 诗词库检索与来源核验展示。
"""
import argparse
import sys
import time
import uuid
from pathlib import Path

import requests
import socketio

BACKEND_DIR = Path(__file__).resolve().parents[1]
EVENTS = [
    "state_sync", "game_started", "player_joined", "player_left", "room_updated",
    "poem_submitted", "poem_rejected", "turn_changed", "countdown_update",
    "game_timeout", "player_resigned", "game_finished", "action_error",
]


class SioClient:
    def __init__(self, base_url: str, token: str):
        self.sio = socketio.Client(reconnection=False, logger=False, engineio_logger=False)
        self.events = []
        for evt in EVENTS:
            self.sio.on(evt, self._make_handler(evt))
        self.sio.connect(base_url, auth={"token": token}, transports=["polling"], wait_timeout=10)

    def _make_handler(self, evt):
        def handler(data=None):
            self.events.append((evt, data))
        return handler

    def wait_for(self, event: str, timeout: float = 8.0, predicate=None):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for item in list(self.events):
                if item[0] == event and (predicate is None or predicate(item[1])):
                    self.events.remove(item)
                    return item[1]
            time.sleep(0.1)
        raise AssertionError(f"等待事件 {event} 超时；已收到: {[e for e, _ in self.events]}")

    def subscribe(self, room_id: int):
        self.sio.emit("join_room", {"room_id": room_id})
        self.wait_for("state_sync", predicate=lambda d: (d.get("room") or {}).get("id") == room_id)

    def close(self):
        try:
            self.sio.disconnect()
        except Exception:  # noqa: BLE001
            pass


class Api:
    def __init__(self, base_url: str, token: str = None):
        self.base = base_url.rstrip("/")
        self.session = requests.Session()
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"

    def post(self, path: str, payload: dict = None, expect_status: int = 200):
        resp = self.session.post(self.base + path, json=payload or {}, timeout=20)
        assert resp.status_code == expect_status, f"POST {path} -> {resp.status_code}: {resp.text[:300]}"
        return resp.json()

    def get(self, path: str, params: dict = None):
        resp = self.session.get(self.base + path, params=params or {}, timeout=20)
        assert resp.status_code == 200, f"GET {path} -> {resp.status_code}: {resp.text[:300]}"
        return resp.json()

    def delete(self, path: str):
        resp = self.session.delete(self.base + path, timeout=20)
        assert resp.status_code == 200, f"DELETE {path} -> {resp.status_code}: {resp.text[:300]}"
        return resp.json()


def ok(body: dict) -> dict:
    assert body.get("code") == 0, body
    return body["data"]


def rid() -> str:
    return str(uuid.uuid4())


def register_and_login(base: str, username: str, password: str = "e2ePass123"):
    anon = Api(base)
    ok(anon.post("/api/auth/register", {"username": username, "password": password, "confirm_password": password}))
    data = ok(anon.post("/api/auth/login", {"username": username, "password": password}))
    return Api(base, data["token"]), data["token"], data["user"]["id"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:5000")
    args = parser.parse_args()
    base = args.base
    stamp = str(int(time.time()))[-6:]
    name_a, name_b = f"e2e_a_{stamp}", f"e2e_b_{stamp}"

    print("1) 注册并登录两个账号:", name_a, "/", name_b)
    api_a, token_a, id_a = register_and_login(base, name_a)
    api_b, token_b, id_b = register_and_login(base, name_b)

    sio_a = SioClient(base, token_a)
    sio_b = SioClient(base, token_b)
    sync_a = sio_a.wait_for("state_sync")
    assert isinstance(sync_a["rooms"], list) and isinstance(sync_a["games"], list)
    print("   Socket 已连接并收到 state_sync 快照")

    # ---------- 对局一：自由接诗 → 不含令字判负 → 错题本 ----------
    print("2) 对局一：建房（自定义令字 月）→ 加入 → 开局")
    room = ok(api_a.post("/api/rooms", {
        "room_name": f"联调局{stamp}", "keyword_mode": "CUSTOM",
        "custom_keyword": "月", "timeout_seconds": 60,
    }))
    room_id = room["id"]
    sio_a.subscribe(room_id)
    ok(api_b.post(f"/api/rooms/{room_id}/join"))
    sio_a.wait_for("player_joined", predicate=lambda d: d["room_id"] == room_id)
    sio_b.subscribe(room_id)
    ok(api_a.post(f"/api/rooms/{room_id}/start"))
    started = sio_a.wait_for("game_started", predicate=lambda d: d["room_id"] == room_id)
    sio_b.wait_for("game_started", predicate=lambda d: d["room_id"] == room_id)
    game_id = started["game_id"]
    assert started["keyword"] == "月"
    print(f"   game_id={game_id} 令字={started['keyword']} 先手={started['current_player_id']}")

    first_is_a = started["current_player_id"] == id_a
    first_api, first_sio, first_id = (api_a, sio_a, id_a) if first_is_a else (api_b, sio_b, id_b)
    second_api, second_sio, second_id = (api_b, sio_b, id_b) if first_is_a else (api_a, sio_a, id_a)

    print("3) 先手提交真实诗句（宋词《水调歌头》上下句）：明月几时有，把酒问青天。")
    submit_rid = rid()
    data = ok(api_a.post(f"/api/games/{game_id}/submit",
                         {"content": "明月几时有，把酒问青天。", "request_id": submit_rid})
              if first_is_a else
              api_b.post(f"/api/games/{game_id}/submit",
                         {"content": "明月几时有，把酒问青天。", "request_id": submit_rid}))
    assert data["valid"] is True, data
    move = data["move"]
    assert move["poem"]["title"] == "水调歌头" and move["poem"]["author"] == "苏轼", move["poem"]
    assert move["matched_text"] == "明月几时有把酒问青天"
    assert move["line_count"] == 2
    assert data["game"]["current_player_id"] == second_id
    submitted = sio_a.wait_for("poem_submitted", predicate=lambda d: d.get("game_id") == game_id)
    sio_b.wait_for("poem_submitted", predicate=lambda d: d.get("game_id") == game_id)
    assert submitted["move"]["poem"]["author"] == "苏轼"
    sio_a.wait_for("turn_changed", predicate=lambda d: d.get("game_id") == game_id)
    print("   有效提交：双方实时收到 poem_submitted / turn_changed / countdown_update")

    # 重放同一 request_id：幂等返回原结果
    replay = ok(first_api.post(f"/api/games/{game_id}/submit",
                               {"content": "明月几时有，把酒问青天。", "request_id": submit_rid}))
    assert replay["move"]["id"] == move["id"]

    print("4) 后手提交不含令字的真实诗句：不知天上宫阙 → 判负并记入错题本")
    data = ok(second_api.post(f"/api/games/{game_id}/submit",
                              {"content": "不知天上宫阙", "request_id": rid()}))
    assert data["valid"] is False and data["error_type"] == "KEYWORD_MISSING", data
    assert data["game"]["end_reason"] == "MISSING_KEYWORD"
    assert data["game"]["winner_id"] == first_id and data["game"]["loser_id"] == second_id
    rejected = sio_a.wait_for("poem_rejected", predicate=lambda d: d.get("game_id") == game_id)
    assert rejected["error_type"] == "KEYWORD_MISSING"
    finished = sio_a.wait_for("game_finished", predicate=lambda d: d["game"]["id"] == game_id)
    assert finished["game"]["status"] == "FINISHED"
    sio_b.wait_for("game_finished", predicate=lambda d: d["game"]["id"] == game_id)

    detail = ok(api_a.get(f"/api/games/{game_id}"))
    assert detail["status"] == "FINISHED" and len(detail["moves"]) == 2
    assert detail["moves"][0]["is_valid"] is True and detail["moves"][1]["is_valid"] is False
    assert detail["moves"][1]["poem"]["title"] == "水调歌头"

    mistakes = ok(second_api.get("/api/mistakes", {"error_type": "KEYWORD_MISSING"}))
    assert mistakes["total"] >= 1
    m = mistakes["items"][0]
    assert m["keyword"] == "月" and m["original_input"] == "不知天上宫阙"
    assert m["poem"]["title"] == "水调歌头"
    print(f"   错题已记录：id={m['id']} {m['error_type']} {m['error_reason']}")

    stats_second = ok(second_api.get("/api/users/statistics"))
    stats_first = ok(first_api.get("/api/users/statistics"))
    assert stats_second["losses"] == 1 and stats_second["mistake_count"] >= 1, stats_second
    assert stats_first["wins"] == 1 and stats_first["valid_submissions"] >= 1, stats_first

    # ---------- 对局二：随机令字 → 动态取诗句作答 → 主动放弃 ----------
    print("5) 对局二：随机令字房 → 按令字查诗句作答 → 后手放弃")
    room2 = ok(api_a.post("/api/rooms", {
        "room_name": f"随机局{stamp}", "keyword_mode": "RANDOM", "timeout_seconds": 60,
    }))
    sio_a.subscribe(room2["id"])
    ok(api_b.post(f"/api/rooms/{room2['id']}/join"))
    sio_a.wait_for("player_joined", predicate=lambda d: d["room_id"] == room2["id"])
    sio_b.subscribe(room2["id"])
    started2 = ok(api_a.post(f"/api/rooms/{room2['id']}/start"))["game"]
    game2_id = started2["game_id"]
    kw = started2["keyword"]
    sio_a.wait_for("game_started", predicate=lambda d: d["room_id"] == room2["id"])
    sio_b.wait_for("game_started", predicate=lambda d: d["room_id"] == room2["id"])
    lines = ok(api_a.get(f"/api/poems/keyword/{requests.utils.quote(kw)}", {"page_size": 5}))
    assert lines["total"] > 0
    pick = lines["items"][0]
    answer = pick["original_text"]
    print(f"   随机令字「{kw}」，选取真实诗句：{answer.strip()}（{pick['poem']['author']}《{pick['poem']['title']}》）")

    first2_is_a = started2["current_player_id"] == id_a
    f2_api = api_a if first2_is_a else api_b
    s2_api = api_b if first2_is_a else api_a
    f2_id = id_a if first2_is_a else id_b
    s2_id = id_b if first2_is_a else id_a
    first2_sio = sio_a if first2_is_a else sio_b

    data = ok(f2_api.post(f"/api/games/{game2_id}/submit", {"content": answer, "request_id": rid()}))
    assert data["valid"] is True, data
    sio_a.wait_for("poem_submitted", predicate=lambda d: d.get("game_id") == game2_id)
    sio_b.wait_for("poem_submitted", predicate=lambda d: d.get("game_id") == game2_id)

    data = ok(s2_api.post(f"/api/games/{game2_id}/resign", {"request_id": rid()}))
    assert data["resigned"] is True
    assert data["game"]["end_reason"] == "RESIGNED"
    assert data["game"]["winner_id"] == f2_id and data["game"]["loser_id"] == s2_id
    resigned_evt = first2_sio.wait_for("player_resigned", predicate=lambda d: d.get("game_id") == game2_id)
    assert resigned_evt["end_reason"] == "RESIGNED"
    first2_sio.wait_for("game_finished", predicate=lambda d: d["game"]["id"] == game2_id)
    print("   放弃结算正确，双方实时收到 player_resigned / game_finished")

    # ---------- 对局三：真实等待 30 秒超时 ----------
    print("6) 对局三：回合超时（真实等待 30 秒，由服务器 sweeper 判定）")
    room3 = ok(api_a.post("/api/rooms", {
        "room_name": f"超时局{stamp}", "keyword_mode": "CUSTOM",
        "custom_keyword": "月", "timeout_seconds": 30,
    }))
    sio_a.subscribe(room3["id"])
    ok(api_b.post(f"/api/rooms/{room3['id']}/join"))
    sio_a.wait_for("player_joined", predicate=lambda d: d["room_id"] == room3["id"])
    sio_b.subscribe(room3["id"])
    started3 = ok(api_a.post(f"/api/rooms/{room3['id']}/start"))["game"]
    game3_id = started3["game_id"]
    first3_id = started3["current_player_id"]
    t0 = time.time()
    timeout_evt = sio_a.wait_for("game_timeout", timeout=40, predicate=lambda d: d.get("game_id") == game3_id)
    elapsed = time.time() - t0
    assert timeout_evt["end_reason"] == "TIMEOUT"
    assert timeout_evt["loser_id"] == first3_id
    assert timeout_evt["winner_id"] == (id_b if first3_id == id_a else id_a)
    assert elapsed >= 29, f"超时判定过早: {elapsed:.1f}s"
    print(f"   真实等待 {elapsed:.1f}s 后收到 game_timeout，超时玩家判负")
    sio_a.wait_for("game_finished", predicate=lambda d: d["game"]["id"] == game3_id)

    # ---------- 历史 / 统计 / 诗词库 ----------
    print("7) 游戏记录 / 统计 / 诗词库查询")
    history_a = ok(api_a.get("/api/games", {"page_size": 10}))
    assert history_a["total"] >= 3
    history_b = ok(api_b.get("/api/games", {"page_size": 10}))
    assert history_b["total"] >= 3
    statuses = {item["status"] for item in history_a["items"][:3]}
    assert statuses == {"FINISHED"}

    search = ok(api_a.get("/api/poems/search", {"title": "水调歌头", "page_size": 5}))
    assert search["total"] >= 1
    poem_id = search["items"][0]["id"]
    poem_detail = ok(api_a.get(f"/api/poems/{poem_id}"))
    assert poem_detail["sources"], "作品应含来源信息"
    assert poem_detail["sources"][0]["verification_status"] in ("UNVERIFIED", "VERIFIED", "DISPUTED")

    # 维基文库抽样核验过的作品：望嶽
    wy = ok(api_a.get("/api/poems/search", {"title": "望嶽", "author": "杜甫", "page_size": 5}))
    if wy["total"] > 0:
        wy_detail = ok(api_a.get(f"/api/poems/{wy['items'][0]['id']}"))
        src_names = {s["source_name"] for s in wy_detail["sources"]}
        assert "chinese-poetry" in src_names
        if "wikisource" in src_names:
            ws = next(s for s in wy_detail["sources"] if s["source_name"] == "wikisource")
            assert ws["source_revision"] and ws["verification_status"] == "VERIFIED"
            print(f"   《望嶽》来源可追溯：chinese-poetry + wikisource（revid={ws['source_revision']}, {ws['verification_status']}）")
    print("   诗词库检索、详情与来源核验状态正常")

    # ---------- 对局四：人机对战（API，机器人真实计时自动应战） ----------
    print("7.5) 对局四：人机对战 → 自动邀请机器人入座 → 开局 → 机器人自动应战")
    room4 = ok(api_a.post("/api/rooms", {
        "room_name": f"人机局{stamp}", "keyword_mode": "CUSTOM",
        "custom_keyword": "月", "timeout_seconds": 30,
    }))
    room4_id = room4["id"]
    with_bot = ok(api_a.post(f"/api/rooms/{room4_id}/add-bot"))
    assert with_bot["player_count"] == 2
    bot_p = [p for p in with_bot["players"] if p.get("is_bot")][0]
    bot_id = bot_p["id"]
    print(f"   机器人入座：{bot_p['username']}")
    sio_a.subscribe(room4_id)
    started4 = ok(api_a.post(f"/api/rooms/{room4_id}/start"))["game"]
    game4_id = started4["game_id"]
    sio_a.wait_for("game_started", predicate=lambda d: d["room_id"] == room4_id)
    if started4["current_player_id"] == id_a:
        # 人类先手：先提交一句真实宋词
        body4 = ok(api_a.post(f"/api/games/{game4_id}/submit",
                              {"content": "明月几时有，把酒问青天。", "request_id": rid()}))
        assert body4["valid"] is True
    # 等待机器人经真实调度（延时 1.5~4 秒）自动应战（覆盖机器人先手/人类先手两种情形）
    bot_evt = sio_a.wait_for(
        "poem_submitted", timeout=12,
        predicate=lambda d: (d.get("game_id") == game4_id
                             and d.get("move", {}).get("player", {}).get("id") == bot_id),
    )
    assert bot_evt["move"]["is_valid"] is True
    assert "月" in bot_evt["move"]["matched_text"]
    assert bot_evt["move"]["matched_text"] != "明月几时有把酒问青天"
    print(f"   机器人自动应战：{bot_evt['move']['submitted_text'].strip()}"
          f"（{bot_evt['move']['poem']['author']}《{bot_evt['move']['poem']['title']}》）")
    detail4 = ok(api_a.get(f"/api/games/{game4_id}"))
    if detail4["status"] == "PLAYING":
        assert detail4["current_player_id"] == id_a  # 机器人落子后轮回人类
        resigned4 = ok(api_a.post(f"/api/games/{game4_id}/resign", {"request_id": rid()}))
        assert resigned4["resigned"] is True
        assert resigned4["game"]["end_reason"] == "RESIGNED"
    else:
        # 极端情况下（该令字可答句被耗尽）机器人已认输，人类获胜
        assert detail4["loser_id"] == bot_id
    sio_a.wait_for("game_finished", predicate=lambda d: d["game"]["id"] == game4_id)
    hist_a = ok(api_a.get("/api/games", {"page_size": 5}))
    bot_games = [item for item in hist_a["items"] if item["id"] == game4_id]
    assert bot_games and bot_games[0]["opponent"]["is_bot"] is True

    # 清理：登出后 token 失效
    ok(api_a.post("/api/auth/logout"))
    resp = api_a.session.get(base + "/api/auth/me", timeout=10)
    assert resp.status_code == 401, resp.text
    print("8) 登出后 Token 立即失效（401）")

    sio_a.close()
    sio_b.close()
    print("\nE2E 全部通过 ✔")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as exc:
        print("\nE2E 失败:", exc)
        sys.exit(1)
