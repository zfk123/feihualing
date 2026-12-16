from app.extensions import db
from app.models import Game, GameMove, IdempotencyRecord, Mistake
from tests.helpers import auth, create_third_player, resign, start_new_game, submit


def test_current_player_resign(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"])
    clock.advance(12)
    resp = resign(client, g["first"]["token"], g["game_id"], "resign-1")
    body = resp.get_json()
    assert resp.status_code == 200 and body["code"] == 0
    data = body["data"]
    assert data["resigned"] is True
    game = data["game"]
    assert game["status"] == "FINISHED"
    assert game["end_reason"] == "RESIGNED"
    assert game["loser_id"] == g["first"]["id"]
    assert game["winner_id"] == g["second"]["id"]
    assert game["duration_seconds"] == 12
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED"
    assert db_game.finished_at == clock.current
    # 放弃不产生错题
    assert db.session.query(Mistake).count() == 0


def test_non_current_player_cannot_resign(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resp = resign(client, g["second"]["token"], g["game_id"], "resign-non-current")
    assert resp.status_code == 409 and resp.get_json()["code"] == 3004
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "PLAYING"
    assert db_game.end_reason is None


def test_resign_after_game_finished_rejected(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    assert resign(client, g["first"]["token"], g["game_id"], "r-1").get_json()["code"] == 0
    # 获胜方尝试放弃 → 已结束
    resp = resign(client, g["second"]["token"], g["game_id"], "r-2")
    assert resp.status_code == 409 and resp.get_json()["code"] == 3003
    # 放弃方用新 request_id 再次放弃 → 幂等返回已结束状态，不重复结算
    finished_at = db.session.get(Game, g["game_id"]).finished_at
    body = resign(client, g["first"]["token"], g["game_id"], "r-3").get_json()
    assert body["code"] == 0
    assert body["data"]["resigned"] is True
    assert body["data"]["game"]["end_reason"] == "RESIGNED"
    assert body["data"]["game"]["finished_at"].replace("T", " ").startswith(
        finished_at.strftime("%Y-%m-%d %H:%M:%S"))
    assert db.session.get(Game, g["game_id"]).finished_at == finished_at


def test_duplicate_resign_same_request_id_replays_response(env, events):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"])
    clock.advance(5)
    resp1 = resign(client, g["first"]["token"], g["game_id"], "dup-resign-1")
    clock.advance(100)  # 时间流逝不影响重放结果
    resp2 = resign(client, g["first"]["token"], g["game_id"], "dup-resign-1")
    assert resp1.get_json() == resp2.get_json()
    assert db.session.query(IdempotencyRecord).count() == 1
    assert [e[0] for e in events].count("player_resigned") == 1
    assert [e[0] for e in events].count("game_finished") == 1


def test_duplicate_resign_double_click_different_request_ids(env, events):
    client = env["client"]
    g = start_new_game(client, env["players"])
    body1 = resign(client, g["first"]["token"], g["game_id"], "click-1").get_json()
    body2 = resign(client, g["first"]["token"], g["game_id"], "click-2").get_json()
    assert body1["code"] == 0 and body2["code"] == 0
    assert body1["data"]["game"]["finished_at"] == body2["data"]["game"]["finished_at"]
    assert body1["data"]["game"]["winner_id"] == body2["data"]["game"]["winner_id"]
    assert [e[0] for e in events].count("game_finished") == 1


def test_submit_after_resign_rejected(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resign(client, g["first"]["token"], g["game_id"], "r-submit-after")
    resp = submit(client, g["first"]["token"], g["game_id"], "举头望明月")
    assert resp.status_code == 409 and resp.get_json()["code"] == 3003
    assert db.session.query(GameMove).count() == 0


def test_resign_and_timeout_at_same_moment(env, events):
    """截止时间已过：放弃请求到达时先按 TIMEOUT 结算，放弃不生效。"""
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(30.001)
    resp = resign(client, g["first"]["token"], g["game_id"], "r-timeout-race")
    assert resp.status_code == 409
    body = resp.get_json()
    assert body["code"] == 3003
    assert body["data"]["game"]["end_reason"] == "TIMEOUT"
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.end_reason == "TIMEOUT"
    assert db_game.loser_id == g["first"]["id"]
    names = [e[0] for e in events]
    assert names.count("game_timeout") == 1
    assert names.count("player_resigned") == 0
    assert names.count("game_finished") == 1


def test_resign_validation_and_permissions(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    carol = create_third_player(client)
    # 缺少 request_id
    resp = client.post(f"/api/games/{g['game_id']}/resign", json={}, headers=auth(g["first"]["token"]))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    # 非参与者
    resp = resign(client, carol["token"], g["game_id"], "carol-resign")
    assert resp.status_code == 403 and resp.get_json()["code"] == 3002
    # 对局不存在
    resp = resign(client, g["first"]["token"], 999999, "missing-game")
    assert resp.status_code == 404 and resp.get_json()["code"] == 3001
    # 以上均未改变对局状态
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "PLAYING"
