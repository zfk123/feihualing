from app.extensions import db
from app.models import Game, GameMove, Mistake
from app.services import game_service
from tests.helpers import auth, resign, start_new_game, submit


def test_boundary_exact_deadline_still_valid(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(30)  # now == turn_deadline：恰好等于截止时刻仍有效
    resp = submit(client, g["first"]["token"], g["game_id"], "举头望明月")
    body = resp.get_json()
    assert body["code"] == 0 and body["data"]["valid"] is True


def test_timeout_30_seconds_settled_by_sweeper(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(30.001)
    settled = game_service.sweep_expired(clock.current)
    assert settled == 1
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED"
    assert db_game.end_reason == "TIMEOUT"
    assert db_game.loser_id == g["first"]["id"]
    assert db_game.winner_id == g["second"]["id"]
    assert db_game.finished_at == clock.current
    # 重复扫描不会重复结算
    assert game_service.sweep_expired(clock.current) == 0


def test_timeout_120_seconds(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=120)
    clock.advance(119)
    assert game_service.sweep_expired(clock.current) == 0
    assert db.session.get(Game, g["game_id"]).status == "PLAYING"
    clock.advance(2)
    assert game_service.sweep_expired(clock.current) == 1
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED" and db_game.end_reason == "TIMEOUT"


def test_late_submit_rejected_and_timeout_settled(env):
    """超时边界检查：定时器尚未触发，玩家超时后提交 → 先结算超时，不接受提交。"""
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(31)
    # 不调用 sweeper，直接提交合法诗句
    resp = submit(client, g["first"]["token"], g["game_id"], "举头望明月")
    body = resp.get_json()
    assert resp.status_code == 200 and body["code"] == 0
    data = body["data"]
    assert data["valid"] is False
    assert data["error_type"] == "TIMEOUT"
    assert data["game"]["status"] == "FINISHED"
    assert data["game"]["end_reason"] == "TIMEOUT"
    assert data["game"]["loser_id"] == g["first"]["id"]
    assert data["game"]["winner_id"] == g["second"]["id"]
    # 超时提交不记错题、不写行动记录
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 0
    assert db.session.query(Mistake).count() == 0
    # 游戏已结束，之后提交被拒绝
    resp = submit(client, g["first"]["token"], g["game_id"], "举头望明月")
    assert resp.status_code == 409 and resp.get_json()["code"] == 3003


def test_late_request_from_non_current_player_triggers_timeout(env):
    """非当前玩家的迟到请求同样先触发超时结算（先于"是否当前玩家"检查）。"""
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(40)
    resp = submit(client, g["second"]["token"], g["game_id"], "举头望明月")
    body = resp.get_json()
    assert body["data"]["error_type"] == "TIMEOUT"
    assert body["data"]["game"]["end_reason"] == "TIMEOUT"
    assert body["data"]["game"]["loser_id"] == g["first"]["id"]  # 当前玩家超时判负
    assert body["data"]["game"]["winner_id"] == g["second"]["id"]
    assert db.session.query(Mistake).count() == 0


def test_lazy_timeout_on_get_detail_without_sweeper(env):
    """定时器延迟未触发：读取对局详情时惰性结算并落库。"""
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(100)
    detail = client.get(f"/api/games/{g['game_id']}",
                        headers=auth(g["second"]["token"])).get_json()["data"]
    assert detail["status"] == "FINISHED"
    assert detail["end_reason"] == "TIMEOUT"
    assert detail["loser_id"] == g["first"]["id"]
    assert detail["winner_id"] == g["second"]["id"]
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED" and db_game.end_reason == "TIMEOUT"
    # 已报告 finished_at 与 clock 一致（毫秒级）
    assert detail["finished_at"].startswith(clock.current.strftime("%Y-%m-%dT%H:%M:%S"))


def test_history_list_also_lazily_settles_expired_games(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(31)
    body = client.get("/api/games", headers=auth(g["second"]["token"])).get_json()["data"]
    item = body["items"][0]
    assert item["status"] == "FINISHED"
    assert item["end_reason"] == "TIMEOUT"
    assert item["my_result"] == "WIN"


def test_resign_after_timeout_cannot_override(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(31)
    resp = resign(client, g["first"]["token"], g["game_id"], "resign-after-timeout")
    assert resp.status_code == 409
    body = resp.get_json()
    assert body["code"] == 3003
    assert body["data"]["game"]["end_reason"] == "TIMEOUT"
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.end_reason == "TIMEOUT"
    assert db_game.loser_id == g["first"]["id"]


def test_browser_closed_game_still_times_out(env):
    """玩家关闭浏览器不做任何操作：sweeper 仍能按期结算（无需任何客户端请求）。"""
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=45)
    clock.advance(44)
    assert game_service.sweep_expired(clock.current) == 0
    clock.advance(2)
    assert game_service.sweep_expired(clock.current) == 1
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED" and db_game.end_reason == "TIMEOUT"


def test_timeout_after_a_valid_move_loses_next_player(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(10)
    body = submit(client, g["first"]["token"], g["game_id"], "举头望明月").get_json()
    assert body["data"]["valid"] is True
    clock.advance(31)  # 轮到后手且超时
    assert game_service.sweep_expired(clock.current) == 1
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.end_reason == "TIMEOUT"
    assert db_game.loser_id == g["second"]["id"]
    assert db_game.winner_id == g["first"]["id"]


def test_timeout_events_broadcast(env, events):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(31)
    game_service.sweep_expired(clock.current)
    names = [e[0] for e in events]
    assert names.count("game_timeout") == 1
    assert names.count("game_finished") == 1
    timeout_payload = next(e[1] for e in events if e[0] == "game_timeout")
    assert timeout_payload["game_id"] == g["game_id"]
    assert timeout_payload["end_reason"] == "TIMEOUT"
    assert timeout_payload["loser_id"] == g["first"]["id"]
    assert timeout_payload["game"]["status"] == "FINISHED"
    # 重复扫描不重复广播
    game_service.sweep_expired(clock.current)
    names = [e[0] for e in events]
    assert names.count("game_finished") == 1
