from app.extensions import socketio
from tests.helpers import auth, create_third_player, make_room, start_new_game, submit


def _names(msgs):
    return [m["name"] for m in msgs]


def _payload(msgs, name):
    for m in msgs:
        if m["name"] == name:
            return m["args"][0]
    return None


def test_socket_requires_valid_token(env):
    app = env["app"]
    assert not socketio.test_client(app).is_connected()
    assert not socketio.test_client(app, auth={"token": "bad-token"}).is_connected()
    assert not socketio.test_client(app, auth={}).is_connected()


def test_socket_rejects_revoked_token(env):
    app, client = env["app"], env["client"]
    token = env["players"]["host"]["token"]
    client.post("/api/auth/logout", headers=auth(token))
    sio = socketio.test_client(app, auth={"token": token})
    assert not sio.is_connected()


def test_connect_receives_state_sync(env):
    app = env["app"]
    token = env["players"]["host"]["token"]
    sio = socketio.test_client(app, auth={"token": token})
    assert sio.is_connected()
    msgs = sio.get_received()
    assert msgs[0]["name"] == "state_sync"
    payload = msgs[0]["args"][0]
    assert payload["rooms"] == [] and payload["games"] == []
    assert payload["server_time_ms"] > 0


def test_room_and_game_events_flow(env):
    app, client = env["app"], env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))

    host_sio = socketio.test_client(app, auth={"token": host["token"]})
    guest_sio = socketio.test_client(app, auth={"token": guest["token"]})
    host_sync = _payload(host_sio.get_received(), "state_sync")
    assert host_sync["rooms"][0]["id"] == room["id"]
    guest_sio.get_received()

    # 开局：双方（room 频道）收到 game_started
    data = client.post(f"/api/rooms/{room['id']}/start",
                       headers=auth(host["token"])).get_json()["data"]
    game_id = data["game_id"]
    first_id = data["game"]["current_player_id"]
    if first_id == host["id"]:
        first_token, first_id, second_id = host["token"], host["id"], guest["id"]
        second_token = guest["token"]
    else:
        first_token, first_id, second_id = guest["token"], guest["id"], host["id"]
        second_token = host["token"]
    for sio in (host_sio, guest_sio):
        msgs = sio.get_received()
        started = _payload(msgs, "game_started")
        assert started is not None
        assert started["game_id"] == game_id
        assert started["keyword"] == "月"
        assert started["current_player_id"] == first_id
        assert started["turn_deadline_ms"] > 0
        assert started["room_name"] == room["room_name"]

    # 有效提交：双方（game 频道）收到 poem_submitted / turn_changed / countdown_update
    submit(client, first_token, game_id, "举头望明月")
    for sio in (host_sio, guest_sio):
        msgs = sio.get_received()
        names = _names(msgs)
        assert "poem_submitted" in names
        assert "turn_changed" in names
        assert "countdown_update" in names
        submitted = _payload(msgs, "poem_submitted")
        assert submitted["game_id"] == game_id
        assert submitted["move"]["submitted_text"] == "举头望明月"
        assert submitted["move"]["poem"]["title"] == "静夜思"
        assert submitted["next_player_id"] == second_id
        assert submitted["turn_number"] == 2
        assert submitted["server_time_ms"] > 0
        changed = _payload(msgs, "turn_changed")
        assert changed["previous_player_id"] == first_id
        assert changed["current_player_id"] == second_id
        countdown = _payload(msgs, "countdown_update")
        assert countdown["current_player_id"] == second_id
        assert countdown["turn_deadline_ms"] == submitted["turn_deadline_ms"]

    # 无效提交：poem_rejected + game_finished
    submit(client, second_token, game_id, "春眠不觉晓")
    for sio in (host_sio, guest_sio):
        msgs = sio.get_received()
        names = _names(msgs)
        assert "poem_rejected" in names and "game_finished" in names
        rejected = _payload(msgs, "poem_rejected")
        assert rejected["error_type"] == "KEYWORD_MISSING"
        assert "月" in rejected["error_reason"]
        assert rejected["submitted_text"] == "春眠不觉晓"
        assert rejected["game_finished"] is True
        finished = _payload(msgs, "game_finished")
        assert finished["game"]["status"] == "FINISHED"
        assert finished["game"]["end_reason"] == "MISSING_KEYWORD"
        assert finished["game"]["winner_id"] == first_id
        assert len(finished["game"]["moves"]) == 2


def test_resign_and_timeout_events_broadcast(env, client):
    app, clock = env["app"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    sio = socketio.test_client(app, auth={"token": g["host"]["token"]})
    sio.get_received()
    # 放弃
    client.post(f"/api/games/{g['game_id']}/resign",
                json={"request_id": "sock-resign-1"}, headers=auth(g["first"]["token"]))
    msgs = sio.get_received()
    names = _names(msgs)
    assert "player_resigned" in names and "game_finished" in names
    resigned = _payload(msgs, "player_resigned")
    assert resigned["end_reason"] == "RESIGNED"
    assert resigned["loser_id"] == g["first"]["id"]
    assert resigned["game"]["status"] == "FINISHED"

    # 超时
    g2 = start_new_game(client, env["players"], timeout_seconds=30, room_name="超时事件局")
    sio.get_received()
    clock.advance(31)
    from app.services import game_service
    game_service.sweep_expired(clock.current)
    msgs = sio.get_received()
    names = _names(msgs)
    assert "game_timeout" in names and "game_finished" in names
    timeout = _payload(msgs, "game_timeout")
    assert timeout["end_reason"] == "TIMEOUT"
    assert timeout["loser_id"] == g2["first"]["id"]
    assert timeout["game"]["status"] == "FINISHED"


def test_join_room_permissions_and_snapshot(env):
    app, client = env["app"], env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    carol = create_third_player(client)
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))

    # 非成员尝试订阅 → 拒绝
    carol_sio = socketio.test_client(app, auth={"token": carol["token"]})
    carol_sio.get_received()
    carol_sio.emit("join_room", {"room_id": room["id"]})
    msgs = carol_sio.get_received()
    assert _names(msgs) == ["action_error"]
    assert msgs[0]["args"][0]["code"] == 2005

    # 成员显式 join_room → state_sync 快照
    host_sio = socketio.test_client(app, auth={"token": host["token"]})
    host_sio.get_received()
    host_sio.emit("join_room", {"room_id": room["id"]})
    sync = _payload(host_sio.get_received(), "state_sync")
    assert sync["room"]["id"] == room["id"]
    assert sync["room"]["player_count"] == 2

    # 非成员收不到房间广播
    client.post(f"/api/rooms/{room['id']}/update", headers=auth(host["token"]),
                json={"room_name": "改名了"})
    assert _payload(host_sio.get_received(), "room_updated")["room"]["room_name"] == "改名了"
    assert carol_sio.get_received() == []


def test_leave_room_stops_events(env):
    app, client = env["app"], env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    host_sio = socketio.test_client(app, auth={"token": host["token"]})
    host_sio.get_received()
    host_sio.emit("leave_room", {"room_id": room["id"]})
    # guest 加入触发 player_joined 广播
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    assert host_sio.get_received() == []


def test_reconnect_receives_active_game_sync(env):
    app, client, clock = env["app"], env["client"], env["clock"]
    g = start_new_game(client, env["players"])
    sio = socketio.test_client(app, auth={"token": g["host"]["token"]})
    assert sio.is_connected()
    msgs = sio.get_received()
    names = _names(msgs)
    assert names[0] == "state_sync"
    sync = msgs[0]["args"][0]
    assert len(sync["games"]) == 1
    game = sync["games"][0]
    assert game["id"] == g["game_id"]
    assert game["status"] == "PLAYING"
    assert game["keyword"] == "月"
    assert game["turn_deadline_ms"] > 0
    assert "countdown_update" in names
    countdown = _payload(msgs, "countdown_update")
    assert countdown["game_id"] == g["game_id"]
    assert countdown["current_player_id"] == g["first"]["id"]
    assert countdown["turn_deadline_ms"] == game["turn_deadline_ms"]

    # 断线重连（新连接）同样收到快照
    sio.disconnect()
    sio2 = socketio.test_client(app, auth={"token": g["host"]["token"]})
    assert sio2.is_connected()
    sync2 = _payload(sio2.get_received(), "state_sync")
    assert sync2["games"][0]["id"] == g["game_id"]


def test_multiple_connections_same_user(env):
    app, client = env["app"], env["client"]
    g = start_new_game(client, env["players"])
    host_sio1 = socketio.test_client(app, auth={"token": g["host"]["token"]})
    host_sio2 = socketio.test_client(app, auth={"token": g["host"]["token"]})
    guest_sio = socketio.test_client(app, auth={"token": g["guest"]["token"]})
    for sio in (host_sio1, host_sio2, guest_sio):
        sio.get_received()
    # 当前玩家通过 HTTP 提交 → 全部连接（含同用户两条）都能收到对局事件
    submit(client, g["first"]["token"], g["game_id"], "举头望明月")
    for sio in (host_sio1, host_sio2, guest_sio):
        msgs = sio.get_received()
        assert "poem_submitted" in _names(msgs)
    # 一名用户断开不影响另一条
    host_sio1.disconnect()
    client.post(f"/api/games/{g['game_id']}/resign",
                json={"request_id": "multi-conn-resign"}, headers=auth(g["second"]["token"]))
    msgs = host_sio2.get_received()
    assert "game_finished" in _names(msgs)
