from app.services import game_service
from tests.helpers import auth, resign, start_new_game, submit


def test_profile_and_initial_statistics(env, client):
    alice = env["players"]["host"]
    prof = client.get("/api/users/profile", headers=auth(alice["token"])).get_json()["data"]
    assert prof["username"] == "alice"
    assert prof["is_active"] is True
    assert prof["created_at"]
    stats = client.get("/api/users/statistics", headers=auth(alice["token"])).get_json()["data"]
    assert stats == {
        "total_games": 0, "wins": 0, "losses": 0, "win_rate": 0.0,
        "valid_submissions": 0, "mistake_count": 0,
    }


def test_profile_and_statistics_require_auth(client):
    assert client.get("/api/users/profile").status_code == 401
    assert client.get("/api/users/statistics").status_code == 401


def _alice_wins_by_timeout(env):
    """让 alice 赢一局（对手超时），且 alice 至少有效提交一次。"""
    client, clock = env["client"], env["clock"]
    alice = env["players"]["host"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    if g["first"]["id"] == alice["id"]:
        body = submit(client, alice["token"], g["game_id"], "举头望明月").get_json()
        assert body["data"]["valid"] is True
    else:
        body = submit(client, g["first"]["token"], g["game_id"], "举头望明月").get_json()
        assert body["data"]["valid"] is True
        body = submit(client, alice["token"], g["game_id"], "明月松间照").get_json()
        assert body["data"]["valid"] is True
    clock.advance(31)
    assert game_service.sweep_expired(clock.current) == 1


def _alice_loses_by_resign(env):
    client = env["client"]
    alice = env["players"]["host"]
    g = start_new_game(client, env["players"], room_name="alice放弃局")
    if g["first"]["id"] != alice["id"]:
        body = submit(client, g["first"]["token"], g["game_id"], "举头望明月").get_json()
        assert body["data"]["valid"] is True
    body = resign(client, alice["token"], g["game_id"], f"alice-resign-{g['game_id']}").get_json()
    assert body["data"]["resigned"] is True


def _alice_loses_by_invalid(env):
    client = env["client"]
    alice = env["players"]["host"]
    g = start_new_game(client, env["players"], room_name="alice错题局")
    if g["first"]["id"] != alice["id"]:
        body = submit(client, g["first"]["token"], g["game_id"], "举头望明月").get_json()
        assert body["data"]["valid"] is True
    body = submit(client, alice["token"], g["game_id"], "海上生明月").get_json()
    assert body["data"]["error_type"] == "POEM_NOT_FOUND"


def test_statistics_after_mixed_games(env, client):
    _alice_wins_by_timeout(env)
    _alice_loses_by_resign(env)
    _alice_loses_by_invalid(env)

    alice = env["players"]["host"]
    bob = env["players"]["guest"]
    stats = client.get("/api/users/statistics", headers=auth(alice["token"])).get_json()["data"]
    assert stats["total_games"] == 3
    assert stats["wins"] == 1
    assert stats["losses"] == 2
    assert stats["win_rate"] == round(1 / 3, 4)
    assert stats["valid_submissions"] == 1  # 仅超时胜局中 alice 的一次有效提交
    assert stats["mistake_count"] == 1

    bob_stats = client.get("/api/users/statistics", headers=auth(bob["token"])).get_json()["data"]
    assert bob_stats["total_games"] == 3
    assert bob_stats["wins"] == 2  # 对手放弃 + 对手无效提交
    assert bob_stats["losses"] == 1
    assert bob_stats["win_rate"] == round(2 / 3, 4)


def test_playing_game_not_counted_until_finished(env, client):
    alice = env["players"]["host"]
    start_new_game(client, env["players"], room_name="进行中不计")
    stats = client.get("/api/users/statistics", headers=auth(alice["token"])).get_json()["data"]
    assert stats["total_games"] == 0
    assert stats["valid_submissions"] == 0
