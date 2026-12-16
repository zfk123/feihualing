"""Socket.IO 事件处理：JWT 鉴权连接、频道订阅（成员校验）、重连状态快照、断线房间清理。"""
import logging
import threading
from typing import Optional

from flask import request
from flask_jwt_extended import decode_token
from flask_socketio import emit
from sqlalchemy import or_

from app.extensions import db, socketio
from app.models import Game, GamePlayer, GameRoom, RevokedToken, User
from app.models.enums import GameStatus, RoomStatus
from app.services import game_service, room_service, socket_notify
from app.utils.clock import to_ms, utcnow

logger = logging.getLogger(__name__)

WAITING = RoomStatus.WAITING.value
PLAYING = RoomStatus.PLAYING.value
GAME_PLAYING = GameStatus.PLAYING.value


def _authenticate(token) -> Optional[User]:
    if not token or not isinstance(token, str):
        return None
    try:
        payload = decode_token(token)
    except Exception:  # noqa: BLE001 - 过期/签名错误/格式错误
        return None
    jti = payload.get("jti")
    if jti and db.session.query(RevokedToken.id).filter_by(jti=jti).first() is not None:
        return None
    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        return None
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    if payload.get("ver") != user.token_version:
        return None
    return user


def _active_rooms_for_user(user_id: int):
    return (
        db.session.query(GameRoom)
        .join(GamePlayer, GamePlayer.room_id == GameRoom.id)
        .filter(GamePlayer.user_id == user_id, GameRoom.status.in_([WAITING, PLAYING]))
        .all()
    )


def _active_games_for_user(user_id: int):
    return (
        db.session.query(Game)
        .filter(Game.status == GAME_PLAYING,
                or_(Game.player1_id == user_id, Game.player2_id == user_id))
        .all()
    )


def _build_snapshot(user_id: int) -> dict:
    """当前用户的房间/对局快照；对已到期的对局先做惰性超时结算。"""
    now = utcnow()
    rooms = _active_rooms_for_user(user_id)
    rooms_data = [room_service.serialize_room(room) for room in rooms]
    game_ids = [game.id for game in _active_games_for_user(user_id)]
    # 结束本次读取事务，避免持事务等待对局锁（结算内部会获取对局锁）
    db.session.remove()
    games_data = []
    for game_id in game_ids:
        game = db.session.get(Game, game_id)
        if game is None:
            continue
        if now > game.turn_deadline:
            db.session.remove()
            game_service.settle_timeout_if_expired(game_id, now)
            game = db.session.get(Game, game_id)
            if game is None:
                continue
        games_data.append(game_service.serialize_game_detail(game))
    return {
        "rooms": rooms_data,
        "games": games_data,
        "server_time_ms": to_ms(now),
    }


def _countdown_payload(game_detail: dict) -> dict:
    return {
        "game_id": game_detail["id"],
        "current_player_id": game_detail["current_player_id"],
        "turn_number": game_detail["turn_number"],
        "turn_deadline": game_detail["turn_deadline"],
        "turn_deadline_ms": game_detail["turn_deadline_ms"],
        "server_time_ms": game_detail["server_time_ms"],
    }


def _schedule_disconnect_cleanup(user_id: int, room_ids) -> None:
    """用户全部连接断开后，宽限期结束再检查其是否仍在等待房间中，静默离开房间。"""
    from flask import current_app

    app = current_app._get_current_object()
    grace = float(app.config.get("DISCONNECT_ROOM_GRACE_SECONDS", 15))

    def run():
        from app.extensions import db
        from app.services import room_service

        with app.app_context():
            try:
                for room_id in room_ids:
                    room_service.cleanup_member_if_disconnected(user_id, room_id)
            except Exception:  # noqa: BLE001
                logger.exception("断线房间清理失败 user_id=%s", user_id)
            finally:
                db.session.remove()

    timer = threading.Timer(max(grace, 0.01), run)
    timer.daemon = True
    timer.start()


def register_socket_events() -> None:
    @socketio.on("connect")
    def handle_connect(auth=None):
        token = auth.get("token") if isinstance(auth, dict) else None
        if not token:
            token = request.args.get("token")
        user = _authenticate(token)
        if user is None:
            logger.info("Socket 连接鉴权失败，拒绝连接")
            return False  # 拒绝连接
        user_id = user.id
        sid = request.sid
        socket_notify.register_sid(user_id, sid)
        try:
            for room in _active_rooms_for_user(user_id):
                socketio.server.enter_room(sid, socket_notify.room_channel(room.id))
            snapshot = _build_snapshot(user_id)
            for game_detail in snapshot["games"]:
                socketio.server.enter_room(sid, socket_notify.game_channel(game_detail["id"]))
            emit("state_sync", snapshot)
            for game_detail in snapshot["games"]:
                if game_detail["status"] == GAME_PLAYING:
                    emit("countdown_update", _countdown_payload(game_detail))
        except Exception:  # noqa: BLE001
            logger.exception("Socket 连接初始化快照失败 user_id=%s", user_id)
        return True

    @socketio.on("disconnect")
    def handle_disconnect(reason=None):
        user_id = socket_notify.unregister_sid(request.sid)
        if user_id is None or socket_notify.sids_for_user(user_id):
            return  # 用户仍有其他在线连接
        try:
            waiting_rooms = [
                room.id for room in _active_rooms_for_user(user_id)
                if room.status == WAITING
            ]
            if waiting_rooms:
                _schedule_disconnect_cleanup(user_id, waiting_rooms)
        except Exception:  # noqa: BLE001
            logger.exception("安排断线房间清理失败 user_id=%s", user_id)

    @socketio.on("join_room")
    def handle_join_room(data=None):
        sid = request.sid
        user_id = socket_notify.user_for_sid(sid)
        if user_id is None:
            return
        try:
            room_id = int((data or {}).get("room_id"))
        except (TypeError, ValueError, AttributeError):
            emit("action_error", {"code": 1000, "message": "room_id 不合法"})
            return
        member = db.session.query(GamePlayer.id).filter_by(
            room_id=room_id, user_id=user_id).first()
        room = db.session.get(GameRoom, room_id)
        if member is None or room is None:
            # 不泄露房间是否存在
            emit("action_error", {"code": 2005, "message": "无权订阅该房间频道"})
            return
        socketio.server.enter_room(sid, socket_notify.room_channel(room_id))
        snapshot = {
            "room": room_service.serialize_room(room),
            "server_time_ms": to_ms(utcnow()),
        }
        game = (
            db.session.query(Game)
            .filter_by(room_id=room_id, status=GAME_PLAYING)
            .order_by(Game.id.desc()).first()
        )
        if game is not None:
            game_detail = game_service.get_game_detail(
                db.session.get(User, user_id), game.id)
            socketio.server.enter_room(sid, socket_notify.game_channel(game.id))
            snapshot["game"] = game_detail
        emit("state_sync", snapshot)
        if game is not None and snapshot.get("game", {}).get("status") == GAME_PLAYING:
            emit("countdown_update", _countdown_payload(snapshot["game"]))

    @socketio.on("leave_room")
    def handle_leave_room(data=None):
        sid = request.sid
        try:
            room_id = int((data or {}).get("room_id"))
        except (TypeError, ValueError, AttributeError):
            return
        socketio.server.leave_room(sid, socket_notify.room_channel(room_id))
