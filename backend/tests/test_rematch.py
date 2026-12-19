"""房间号复用与“再来一局”复用房间行为测试。"""
from app.extensions import db, socketio
from app.models import Game, GamePlayer, GameRoom, User
from app.services import room_service
from tests.helpers import auth, create_third_player, make_room, start_new_game, submit


def _finish_game(client, env, **room_overrides):
    g = start_new_game(client, env["players"], **room_overrides)
    resp = client.post(
        f"/api/games/{g['game_id']}/resign",
        json={"request_id": f"resign-rematch-{g['game_id']}"},
        headers=auth(g["first"]["token"]),
    )
    body = resp.get_json()
    assert body["code"] == 0, body
    return g


# ---------- 房间号复用 ----------

def test_room_id_reused_after_dissolve(env):
    client = env["client"]
    host = env["players"]["host"]
    first = make_room(client, host["token"], room_name="房间一")
    assert first["id"] == 1
    assert client.post(f"/api/rooms/{first['id']}/leave",
                       headers=auth(host["token"])).get_json()["code"] == 0
    assert db.session.get(GameRoom, first["id"]) is None
    second = make_room(client, host["token"], room_name="房间二")
    assert second["id"] == first["id"]


def test_room_id_reused_after_finished_room_closed(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    g = _finish_game(client, env, room_name="结束后复用")
    room_id = g["room"]["id"]
    # 对局结束后房间先保留等待“再来一局”
    assert db.session.get(GameRoom, room_id) is not None
    # 两名玩家离开房间后房间解散删除，房间号可复用
    assert client.post(f"/api/rooms/{room_id}/leave",
                       headers=auth(guest["token"])).get_json()["code"] == 0
    assert client.post(f"/api/rooms/{room_id}/leave",
                       headers=auth(host["token"])).get_json()["code"] == 0
    db.session.expire_all()
    assert db.session.get(GameRoom, room_id) is None
    reused = make_room(client, host["token"], room_name="复用房间")
    assert reused["id"] == room_id


def test_smallest_free_room_id_is_reused(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    r1 = make_room(client, host["token"], room_name="复用一")
    r2 = make_room(client, host["token"], room_name="复用二")
    r3 = make_room(client, host["token"], room_name="复用三")
    assert [r1["id"], r2["id"], r3["id"]] == [1, 2, 3]
    client.post(f"/api/rooms/{r2['id']}/join", headers=auth(guest["token"]))
    # 两名玩家都离开中间房间，释放房间号 2
    client.post(f"/api/rooms/{r2['id']}/leave", headers=auth(guest["token"]))
    client.post(f"/api/rooms/{r2['id']}/leave", headers=auth(host["token"]))
    db.session.remove()
    reused = make_room(client, host["token"], room_name="复用四")
    assert reused["id"] == 2


# ---------- 再来一局：复用房间但由房主手动开始 ----------

def test_rematch_two_players_waits_for_host_start(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    g = _finish_game(client, env, room_name="双人再来一局")
    room_id = g["room"]["id"]

    # 点击“再来一局”只复用房间进入等待，不自动开局
    body = client.post(f"/api/games/{g['game_id']}/rematch",
                       headers=auth(host["token"])).get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["started"] is False and data["game_id"] is None
    assert data["room"]["id"] == room_id
    assert data["room"]["status"] == "WAITING"
    assert data["room"]["player_count"] == 2
    db.session.expire_all()
    assert db.session.query(Game).filter_by(room_id=room_id).count() == 1
    assert db.session.get(GameRoom, room_id).status == "WAITING"

    # 另一名玩家点击“再来一局”同样只是回到等待中的同一房间
    body2 = client.post(f"/api/games/{g['game_id']}/rematch",
                        headers=auth(guest["token"])).get_json()
    assert body2["code"] == 0
    assert body2["data"]["started"] is False
    assert body2["data"]["room"]["id"] == room_id
    assert db.session.query(Game).filter_by(room_id=room_id).count() == 1

    # 仍需房主点击开始游戏
    start = client.post(f"/api/rooms/{room_id}/start",
                        headers=auth(host["token"])).get_json()
    assert start["code"] == 0
    new_game_id = start["data"]["game_id"]
    assert new_game_id != g["game_id"]
    assert start["data"]["game"]["room_id"] == room_id
    assert start["data"]["game"]["keyword"] == "月"
    assert {start["data"]["game"]["player1"]["id"], start["data"]["game"]["player2"]["id"]} == {
        host["id"], guest["id"],
    }


def test_rematch_after_guest_leaves_waits_and_host_can_invite_bot(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    g = _finish_game(client, env, room_name="一人留下再来一局")
    room_id = g["room"]["id"]

    # 上一局结束后访客离开房间
    assert client.post(f"/api/rooms/{room_id}/leave",
                       headers=auth(guest["token"])).get_json()["code"] == 0
    room = db.session.get(GameRoom, room_id)
    assert room.status == "WAITING" and room.host_id == host["id"]
    assert db.session.query(GamePlayer).filter_by(room_id=room_id).count() == 1

    # 房主点击“再来一局”：等待玩家加入，仍可邀请机器人
    body = client.post(f"/api/games/{g['game_id']}/rematch",
                       headers=auth(host["token"])).get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["started"] is False
    assert data["room"]["id"] == room_id
    assert data["room"]["player_count"] == 1
    assert data["room"]["host"]["id"] == host["id"]
    assert db.session.get(GameRoom, room_id).status == "WAITING"

    with_bot = client.post(f"/api/rooms/{room_id}/add-bot",
                           headers=auth(host["token"])).get_json()
    assert with_bot["code"] == 0
    assert with_bot["data"]["player_count"] == 2
    started = client.post(f"/api/rooms/{room_id}/start",
                          headers=auth(host["token"])).get_json()
    assert started["code"] == 0
    assert started["data"]["game"]["room_id"] == room_id
    assert any(p["is_bot"] for p in started["data"]["game"]["players"])


def test_rematch_after_host_leaves_transfers_host_and_allows_bot(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    g = _finish_game(client, env, room_name="房主离开再来一局")
    room_id = g["room"]["id"]

    # 房主离开，访客成为新房主
    assert client.post(f"/api/rooms/{room_id}/leave",
                       headers=auth(host["token"])).get_json()["code"] == 0
    body = client.post(f"/api/games/{g['game_id']}/rematch",
                       headers=auth(guest["token"])).get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["started"] is False
    assert data["room"]["id"] == room_id
    assert data["room"]["host"]["id"] == guest["id"]
    assert data["room"]["player_count"] == 1
    # 新房主可以邀请机器人
    with_bot = client.post(f"/api/rooms/{room_id}/add-bot",
                           headers=auth(guest["token"])).get_json()
    assert with_bot["code"] == 0
    assert with_bot["data"]["player_count"] == 2


def test_rematch_after_bot_game_does_not_auto_invite_or_start(env, monkeypatch):
    client = env["client"]
    host = env["players"]["host"]
    room = make_room(client, host["token"], room_name="人机再来一局")
    room_id = room["id"]
    with_bot = client.post(f"/api/rooms/{room_id}/add-bot",
                           headers=auth(host["token"])).get_json()["data"]
    bot_id = [p["id"] for p in with_bot["players"] if p["is_bot"]][0]
    monkeypatch.setattr(room_service.secrets, "choice", lambda seq: seq[0])
    started = client.post(f"/api/rooms/{room_id}/start",
                          headers=auth(host["token"])).get_json()["data"]
    game_id = started["game_id"]
    # 人类先手提交错误诗句结束对局
    resp = submit(client, host["token"], game_id, "根本不存在的诗句").get_json()
    assert resp["data"]["game"]["status"] == "FINISHED"

    db.session.expire_all()
    db_room = db.session.get(GameRoom, room_id)
    assert db_room is not None and db_room.status == "WAITING"
    members = db.session.query(GamePlayer).filter_by(room_id=room_id).all()
    assert [gp.user_id for gp in members] == [host["id"]]
    assert db.session.get(User, bot_id) is not None  # 机器人账号保留用于历史战绩
    assert db.session.query(Game).filter_by(room_id=room_id).count() == 1

    # 再来一局不自动邀请机器人、不自动开局
    body = client.post(f"/api/games/{game_id}/rematch",
                       headers=auth(host["token"])).get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["started"] is False
    assert data["room"]["id"] == room_id
    assert data["room"]["status"] == "WAITING"
    assert data["room"]["player_count"] == 1
    assert [p["id"] for p in data["room"]["players"]] == [host["id"]]
    assert db.session.query(Game).filter_by(room_id=room_id).count() == 1

    # 等待状态可手动邀请机器人后由房主开始
    again_bot = client.post(f"/api/rooms/{room_id}/add-bot",
                            headers=auth(host["token"])).get_json()
    assert again_bot["code"] == 0 and again_bot["data"]["player_count"] == 2
    next_game = client.post(f"/api/rooms/{room_id}/start",
                            headers=auth(host["token"])).get_json()
    assert next_game["code"] == 0
    assert next_game["data"]["game_id"] != game_id
    assert next_game["data"]["game"]["room_id"] == room_id


def test_rematch_errors_permissions_and_dissolved_room(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    carol = create_third_player(client)

    # 对局未结束时不能再来一局
    active = start_new_game(client, env["players"], room_name="进行中")
    resp = client.post(f"/api/games/{active['game_id']}/rematch",
                       headers=auth(host["token"]))
    assert resp.status_code == 409 and resp.get_json()["code"] == 3003

    # 非对局参与者不能再来一局
    g = _finish_game(client, env, room_name="权限校验")
    resp = client.post(f"/api/games/{g['game_id']}/rematch", headers=auth(carol["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 3002

    # 已离开房间的原参与者不能再来一局
    client.post(f"/api/rooms/{g['room']['id']}/leave", headers=auth(guest["token"]))
    resp = client.post(f"/api/games/{g['game_id']}/rematch", headers=auth(guest["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2005

    # 双方都离开房间后房间被删除，原结果页不能再来一局
    client.post(f"/api/rooms/{g['room']['id']}/leave", headers=auth(host["token"]))
    resp = client.post(f"/api/games/{g['game_id']}/rematch", headers=auth(host["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001
    resp = client.post("/api/games/99999/rematch", headers=auth(host["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 3001


def test_rematch_broadcasts_room_event_and_game_started(env):
    app, client = env["app"], env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    g = _finish_game(client, env, room_name="事件再来一局")
    room_id = g["room"]["id"]

    host_sio = socketio.test_client(app, auth={"token": host["token"]})
    guest_sio = socketio.test_client(app, auth={"token": guest["token"]})
    host_sio.get_received()
    guest_sio.get_received()

    client.post(f"/api/games/{g['game_id']}/rematch", headers=auth(host["token"]))
    for sio in (host_sio, guest_sio):
        msgs = sio.get_received()
        rematch = next((m for m in msgs if m["name"] == "rematch_requested"), None)
        assert rematch is not None
        assert rematch["args"][0]["room_id"] == room_id
        assert rematch["args"][0]["room"]["id"] == room_id

    started = client.post(f"/api/rooms/{room_id}/start",
                          headers=auth(host["token"])).get_json()["data"]
    for sio in (host_sio, guest_sio):
        msgs = sio.get_received()
        event = next((m for m in msgs if m["name"] == "game_started"), None)
        assert event is not None
        assert event["args"][0]["game_id"] == started["game_id"]
    host_sio.disconnect()
    guest_sio.disconnect()
