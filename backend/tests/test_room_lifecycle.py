import time

from app.extensions import db, socketio
from app.models import GamePlayer, GameRoom
from app.services import room_service, socket_notify
from tests.helpers import auth, create_third_player, make_room


def test_host_leave_transfers_host_and_both_leave_dissolves(env):
    """房主离开→移交房主；最后一名玩家离开→房间自动解散。"""
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))

    # 房主离开：房间保留并移交房主给另一名玩家
    body = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(host["token"])).get_json()
    assert body["code"] == 0
    detail = client.get(f"/api/rooms/{room['id']}", headers=auth(guest["token"])).get_json()["data"]
    assert detail["status"] == "WAITING"
    assert detail["player_count"] == 1
    assert detail["host"]["id"] == guest["id"]
    assert detail["players"] == [
        {"id": guest["id"], "username": guest["username"], "avatar_url": None,
         "is_host": True, "is_bot": False}
    ]
    # 新房主获得房主权限
    updated = client.post(f"/api/rooms/{room['id']}/update", headers=auth(guest["token"]),
                          json={"room_name": "移交后的房间"}).get_json()
    assert updated["code"] == 0 and updated["data"]["room_name"] == "移交后的房间"
    # 前房主已不是成员：不能再离开/开局/加入? 可重新加入（等待中未满员）
    resp = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(host["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2005
    resp = client.post(f"/api/rooms/{room['id']}/start", headers=auth(host["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2004

    # 最后一名玩家离开 → 房间自动解散并从数据库删除
    body = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(guest["token"])).get_json()
    assert body["code"] == 0
    resp = client.get(f"/api/rooms/{room['id']}", headers=auth(guest["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001
    assert db.session.get(GameRoom, room["id"]) is None
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 0
    # 解散后不可再加入（房间已不存在）
    carol = create_third_player(client)
    resp = client.post(f"/api/rooms/{room['id']}/join", headers=auth(carol["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001
    # 已解散房间再次离开 → 房间不存在
    resp = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(guest["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001


def test_guest_leaves_then_host_leaves_dissolves_room(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    # 访客先离开：房间仍等待房主
    client.post(f"/api/rooms/{room['id']}/leave", headers=auth(guest["token"]))
    detail = client.get(f"/api/rooms/{room['id']}", headers=auth(host["token"])).get_json()["data"]
    assert detail["status"] == "WAITING" and detail["player_count"] == 1
    assert detail["host"]["id"] == host["id"]
    # 房主再离开 → 房间解散并从数据库删除
    client.post(f"/api/rooms/{room['id']}/leave", headers=auth(host["token"]))
    resp = client.get(f"/api/rooms/{room['id']}", headers=auth(host["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001
    assert db.session.get(GameRoom, room["id"]) is None
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 0


def test_cleanup_member_if_disconnected_respects_online_sids(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    # 有在线连接时不清理
    socket_notify.register_sid(guest["id"], "sid-guest-1")
    try:
        assert room_service.cleanup_member_if_disconnected(guest["id"], room["id"]) is False
        assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 2
    finally:
        socket_notify.unregister_sid("sid-guest-1")
    # 连接全部断开后清理：访客被移出，房主仍在
    assert room_service.cleanup_member_if_disconnected(guest["id"], room["id"]) is True
    db.session.expire_all()
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 1
    db_room = db.session.get(GameRoom, room["id"])
    assert db_room.status == "WAITING" and db_room.host_id == host["id"]
    # 房主断线清理 → 无剩余玩家 → 房间自动解散并删除
    assert room_service.cleanup_member_if_disconnected(host["id"], room["id"]) is True
    db.session.expire_all()
    assert db.session.get(GameRoom, room["id"]) is None
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 0
    # 已解散（记录已删除）后重复调用无副作用
    assert room_service.cleanup_member_if_disconnected(host["id"], room["id"]) is False


def test_socket_disconnect_triggers_room_cleanup(env):
    """真实 Socket 断开（模拟关闭浏览器）→ 宽限期后自动离开房间；双方都断开 → 房间解散。"""
    app, client = env["app"], env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    host_sio = socketio.test_client(app, auth={"token": host["token"]})
    guest_sio = socketio.test_client(app, auth={"token": guest["token"]})
    host_sio.get_received()
    guest_sio.get_received()

    guest_sio.disconnect()
    db.session.remove()
    deadline = time.time() + 4
    while time.time() < deadline:
        # 查询后立即释放会话，避免测试会话滞留连接
        db.session.remove()
        removed = db.session.query(GamePlayer).filter_by(
            room_id=room["id"], user_id=guest["id"]).count() == 0
        db.session.remove()
        if removed:
            break
        time.sleep(0.05)
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"], user_id=guest["id"]).count() == 0
    db_room = db.session.get(GameRoom, room["id"])
    assert db_room.status == "WAITING" and db_room.host_id == host["id"]

    host_sio.disconnect()
    deadline = time.time() + 4
    while time.time() < deadline:
        db.session.remove()
        gone = db.session.get(GameRoom, room["id"]) is None
        db.session.remove()
        if gone:
            break
        time.sleep(0.05)
    assert db.session.get(GameRoom, room["id"]) is None
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 0
