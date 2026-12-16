from app.extensions import db
from app.models import Game, GameRoom, Keyword
from app.utils.clock import to_ms
from tests.helpers import (
    auth,
    create_third_player,
    make_room,
    start_new_game,
    submit,
)


def _create(client, token, **overrides):
    payload = {"room_name": "明月几时有", "keyword_mode": "RANDOM"}
    payload.update(overrides)
    return client.post("/api/rooms", json=payload, headers=auth(token))


# ---------- 创建房间 ----------

def test_create_room_success(env):
    client = env["client"]
    token = env["players"]["host"]["token"]
    resp = _create(client, token, room_name="  明月几时有  ")
    body = resp.get_json()
    assert resp.status_code == 200 and body["code"] == 0
    room = body["data"]
    assert room["room_name"] == "明月几时有"  # 去除首尾空格
    assert room["status"] == "WAITING"
    assert room["keyword_mode"] == "RANDOM"
    assert room["custom_keyword"] is None
    assert room["timeout_seconds"] == 60  # 默认 60
    assert room["player_count"] == 1
    assert room["max_players"] == 2
    assert room["host"]["username"] == "alice"
    assert room["players"] == [{"id": env["players"]["host"]["id"], "username": "alice", "is_host": True, "is_bot": False}]


def test_create_room_requires_auth(env):
    resp = env["client"].post("/api/rooms", json={"room_name": "房间一", "keyword_mode": "RANDOM"})
    assert resp.status_code == 401 and resp.get_json()["code"] == 1001


def test_create_room_name_validation(env):
    client = env["client"]
    token = env["players"]["host"]["token"]
    for bad_name in ["", "   ", "单", "a" * 31, "房间 名称", "房间!名称", None, 123]:
        resp = _create(client, token, room_name=bad_name)
        assert resp.status_code == 400, bad_name
        assert resp.get_json()["code"] == 1000, bad_name
    # 中文/英文/数字混合合法
    resp = _create(client, token, room_name="FeiHuaLing123飞花令")
    assert resp.get_json()["code"] == 0


def test_create_room_timeout_bounds(env):
    client = env["client"]
    token = env["players"]["host"]["token"]
    for bad in [29, 121, 0, -5, 30.5, "60", True]:
        resp = _create(client, token, timeout_seconds=bad)
        assert resp.status_code == 400, bad
        assert resp.get_json()["code"] == 1000, bad
    for ok_value in [30, 45, 120]:
        resp = _create(client, token, timeout_seconds=ok_value)
        assert resp.get_json()["code"] == 0, ok_value
        assert resp.get_json()["data"]["timeout_seconds"] == ok_value


def test_create_room_custom_keyword(env):
    client = env["client"]
    token = env["players"]["host"]["token"]
    # 合法可玩令字
    resp = _create(client, token, keyword_mode="CUSTOM", custom_keyword="月")
    body = resp.get_json()
    assert body["code"] == 0
    assert body["data"]["keyword_mode"] == "CUSTOM"
    assert body["data"]["custom_keyword"] == "月"
    # 不可玩汉字（出现次数不足阈值）
    resp = _create(client, token, keyword_mode="CUSTOM", custom_keyword="花")
    assert resp.status_code == 400 and resp.get_json()["code"] == 2007
    # 令字库中不存在
    resp = _create(client, token, keyword_mode="CUSTOM", custom_keyword="龙")
    assert resp.status_code == 400 and resp.get_json()["code"] == 2007
    # 非单个汉字
    for bad in ["月亮", "a", "", "。", None]:
        resp = _create(client, token, keyword_mode="CUSTOM", custom_keyword=bad)
        assert resp.status_code == 400 and resp.get_json()["code"] == 1000, bad
    # 模式非法
    resp = _create(client, token, keyword_mode="OTHER")
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000


# ---------- 加入房间 ----------

def test_join_room_success_and_idempotent(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    resp = client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    body = resp.get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["player_count"] == 2
    assert {p["username"] for p in data["players"]} == {"alice", "bob"}
    # 重复加入（幂等成功，不重复占位）
    resp = client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    assert resp.get_json()["code"] == 0
    assert resp.get_json()["data"]["player_count"] == 2
    # 房主加入自己房间同样幂等
    resp = client.post(f"/api/rooms/{room['id']}/join", headers=auth(host["token"]))
    assert resp.get_json()["code"] == 0
    assert resp.get_json()["data"]["player_count"] == 2


def test_join_room_full(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    carol = create_third_player(client)
    resp = client.post(f"/api/rooms/{room['id']}/join", headers=auth(carol["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2002


def test_join_room_not_found(env):
    client = env["client"]
    resp = client.post("/api/rooms/99999/join", headers=auth(env["players"]["host"]["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001


def test_join_started_or_closed_or_finished_room(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    carol = create_third_player(client)
    # 已开局
    g = start_new_game(client, env["players"])
    resp = client.post(f"/api/rooms/{g['room']['id']}/join", headers=auth(carol["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2003
    # 已结束（放弃）
    client.post(f"/api/games/{g['game_id']}/resign",
                json={"request_id": "resign-1"}, headers=auth(g["first"]["token"]))
    resp = client.post(f"/api/rooms/{g['room']['id']}/join", headers=auth(carol["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2003
    # 已关闭（房主离开等待房间）
    room2 = make_room(client, host["token"], room_name="第二间")
    client.post(f"/api/rooms/{room2['id']}/leave", headers=auth(host["token"]))
    resp = client.post(f"/api/rooms/{room2['id']}/join", headers=auth(carol["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2003


# ---------- 开局 ----------

def test_start_requires_host_and_two_players(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    # 非房主不能开局
    resp = client.post(f"/api/rooms/{room['id']}/start", headers=auth(guest["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2004
    # 人数不足
    resp = client.post(f"/api/rooms/{room['id']}/start", headers=auth(host["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2008
    # 两人齐后开局成功
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    resp = client.post(f"/api/rooms/{room['id']}/start", headers=auth(host["token"]))
    body = resp.get_json()
    assert body["code"] == 0
    game = body["data"]["game"]
    assert game["keyword"] == "月"
    assert game["timeout_seconds"] == 60
    assert game["turn_number"] == 1
    assert game["current_player_id"] in (host["id"], guest["id"])
    assert {game["player1"]["username"], game["player2"]["username"]} == {"alice", "bob"}
    assert body["data"]["game_id"] == game["id"]


def test_start_random_keyword_and_timeout(env):
    client = env["client"]
    clock = env["clock"]
    g = start_new_game(client, env["players"], keyword_mode="RANDOM", custom_keyword=None,
                       timeout_seconds=45, room_name="随机令字局")
    game = g["game"]
    playable = {c for (c,) in db.session.query(Keyword.character).filter(Keyword.is_playable.is_(True))}
    assert game["keyword"] in playable
    assert game["timeout_seconds"] == 45
    assert game["turn_deadline_ms"] == to_ms(clock.current) + 45 * 1000
    db_room = db.session.get(GameRoom, g["room"]["id"])
    assert db_room.status == "PLAYING"
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "PLAYING"


def test_start_idempotent_double_start(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    first = client.post(f"/api/rooms/{room['id']}/start", headers=auth(host["token"])).get_json()
    second = client.post(f"/api/rooms/{room['id']}/start", headers=auth(host["token"])).get_json()
    assert first["code"] == 0 and second["code"] == 0
    assert first["data"]["game_id"] == second["data"]["game_id"]
    assert db.session.query(Game).filter_by(room_id=room["id"]).count() == 1
    # 非房主在已开局后再次 start 仍然报非房主
    resp = client.post(f"/api/rooms/{room['id']}/start", headers=auth(guest["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2004


# ---------- 修改配置 ----------

def test_update_room_by_host(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    resp = client.post(f"/api/rooms/{room['id']}/update", headers=auth(host["token"]), json={
        "room_name": "新名字", "timeout_seconds": 90,
        "keyword_mode": "CUSTOM", "custom_keyword": "明",
    })
    body = resp.get_json()
    assert body["code"] == 0
    assert body["data"]["room_name"] == "新名字"
    assert body["data"]["timeout_seconds"] == 90
    assert body["data"]["custom_keyword"] == "明"
    # 切回 RANDOM 清空自定义令字
    body = client.post(f"/api/rooms/{room['id']}/update", headers=auth(host["token"]),
                       json={"keyword_mode": "RANDOM"}).get_json()
    assert body["data"]["keyword_mode"] == "RANDOM"
    assert body["data"]["custom_keyword"] is None
    # 非法值
    resp = client.post(f"/api/rooms/{room['id']}/update", headers=auth(host["token"]),
                       json={"timeout_seconds": 300})
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    resp = client.post(f"/api/rooms/{room['id']}/update", headers=auth(host["token"]),
                       json={"keyword_mode": "CUSTOM", "custom_keyword": "花"})
    assert resp.status_code == 400 and resp.get_json()["code"] == 2007
    # 非房主
    resp = client.post(f"/api/rooms/{room['id']}/update", headers=auth(guest["token"]),
                       json={"room_name": "改名"})
    assert resp.status_code == 403 and resp.get_json()["code"] == 2004
    # 不存在
    resp = client.post("/api/rooms/99999/update", headers=auth(host["token"]), json={"room_name": "x"})
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001


def test_update_room_after_start_rejected(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resp = client.post(f"/api/rooms/{g['room']['id']}/update",
                       headers=auth(g["host"]["token"]), json={"room_name": "游戏后改名"})
    assert resp.status_code == 409 and resp.get_json()["code"] == 2003
    db_room = db.session.get(GameRoom, g["room"]["id"])
    assert db_room.room_name == g["room"]["room_name"]


# ---------- 离开房间 ----------

def test_leave_room_flow(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    carol = create_third_player(client)
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    # 非成员离开
    resp = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(carol["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2005
    # 普通玩家离开
    resp = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(guest["token"]))
    assert resp.get_json()["code"] == 0
    detail = client.get(f"/api/rooms/{room['id']}", headers=auth(host["token"])).get_json()["data"]
    assert detail["player_count"] == 1 and detail["status"] == "WAITING"
    # 房主离开 → 房间关闭
    resp = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(host["token"]))
    assert resp.get_json()["code"] == 0
    detail = client.get(f"/api/rooms/{room['id']}", headers=auth(host["token"])).get_json()["data"]
    assert detail["status"] == "CLOSED"
    assert detail["player_count"] == 0
    # 已关闭房间再次离开 → 幂等成功
    resp = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(host["token"]))
    assert resp.get_json()["code"] == 0


def test_leave_playing_room_rejected(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resp = client.post(f"/api/rooms/{g['room']['id']}/leave", headers=auth(g["first"]["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2006
    resp = client.post(f"/api/rooms/{g['room']['id']}/leave", headers=auth(g["second"]["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2006


# ---------- 房间列表 ----------

def test_room_list_filter_pagination_and_can_join(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    carol = create_third_player(client)
    room1 = make_room(client, host["token"], room_name="等待一人")
    room2 = make_room(client, host["token"], room_name="等待已满")
    client.post(f"/api/rooms/{room2['id']}/join", headers=auth(guest["token"]))
    room3 = make_room(client, host["token"], room_name="已开局")
    # 第三人加入 room3 前先由 guest?  guest 在 room2 中也可加入 room3？允许（无全局限制）
    client.post(f"/api/rooms/{room3['id']}/join", headers=auth(guest["token"]))
    client.post(f"/api/rooms/{room3['id']}/start", headers=auth(host["token"]))
    room4 = make_room(client, host["token"], room_name="已关闭")
    client.post(f"/api/rooms/{room4['id']}/leave", headers=auth(host["token"]))

    body = client.get("/api/rooms?page_size=50", headers=auth(carol["token"])).get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["total"] == 4
    items = {item["room_name"]: item for item in data["items"]}
    # 最新创建的房间排在前面
    assert [item["room_name"] for item in data["items"]] == ["已关闭", "已开局", "等待已满", "等待一人"]
    assert items["等待一人"]["can_join"] is True
    assert items["等待一人"]["player_count"] == 1
    assert items["等待一人"]["host"]["username"] == "alice"
    assert items["等待已满"]["can_join"] is False
    assert items["已开局"]["can_join"] is False
    assert items["已开局"]["status"] == "PLAYING"
    assert items["已关闭"]["status"] == "CLOSED"
    # 状态筛选
    body = client.get("/api/rooms?status=WAITING&page_size=50", headers=auth(carol["token"])).get_json()
    assert {item["room_name"] for item in body["data"]["items"]} == {"等待一人", "等待已满"}
    body = client.get("/api/rooms?status=PLAYING&page_size=50", headers=auth(carol["token"])).get_json()
    assert [item["room_name"] for item in body["data"]["items"]] == ["已开局"]
    # 非法状态
    resp = client.get("/api/rooms?status=UNKNOWN", headers=auth(carol["token"]))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    # 分页
    body = client.get("/api/rooms?page=1&page_size=2", headers=auth(carol["token"])).get_json()
    assert len(body["data"]["items"]) == 2 and body["data"]["total"] == 4
    body = client.get("/api/rooms?page=2&page_size=2", headers=auth(carol["token"])).get_json()
    assert len(body["data"]["items"]) == 2
    # 房主视角：自己所在的等待房间 can_join=False
    body = client.get("/api/rooms?status=WAITING&page_size=50", headers=auth(host["token"])).get_json()
    mine = {item["room_name"]: item for item in body["data"]["items"]}
    assert mine["等待一人"]["can_join"] is False

    # 房间详情
    detail = client.get(f"/api/rooms/{room1['id']}", headers=auth(carol["token"])).get_json()
    assert detail["data"]["room_name"] == "等待一人"
    resp = client.get("/api/rooms/99999", headers=auth(carol["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001
