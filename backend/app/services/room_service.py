"""房间服务：创建/列表/详情/加入/离开/更新/开局（含 CAS 防双开局）。"""
import logging
import secrets
from datetime import timedelta
from typing import Optional

from flask import current_app
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import Game, GamePlayer, GameRoom, User
from app.models.enums import BotDifficulty, GameStatus, KeywordMode, RoomStatus
from app.services import game_service, poem_service, socket_notify, user_service
from app.utils.clock import to_iso, utcnow
from app.utils.locking import room_alloc_lock, room_lock
from app.utils.validators import (
    validate_keyword_character,
    validate_room_name,
    validate_timeout_seconds,
)

logger = logging.getLogger(__name__)

WAITING = RoomStatus.WAITING.value
PLAYING = RoomStatus.PLAYING.value


def serialize_room(room: GameRoom) -> dict:
    players = [
        {
            "id": gp.user.id,
            "username": gp.user.username,
            "avatar_url": user_service.avatar_url_for(gp.user),
            "is_host": gp.user_id == room.host_id,
            "is_bot": bool(getattr(gp.user, "is_bot", False)),
        }
        for gp in room.players
    ]
    return {
        "id": room.id,
        "room_name": room.room_name,
        "status": room.status,
        "host": {"id": room.host.id, "username": room.host.username,
                 "avatar_url": user_service.avatar_url_for(room.host),
                 "is_bot": bool(getattr(room.host, "is_bot", False))},
        "keyword_mode": room.keyword_mode,
        "custom_keyword": room.custom_keyword if room.keyword_mode == KeywordMode.CUSTOM.value else None,
        "bot_difficulty": room.bot_difficulty,
        "timeout_seconds": room.timeout_seconds,
        "players": players,
        "player_count": len(players),
        "max_players": 2,
        "created_at": to_iso(room.created_at),
        "updated_at": to_iso(room.updated_at),
    }


def _timeout_bounds():
    cfg = current_app.config
    return cfg["TIMEOUT_MIN_SECONDS"], cfg["TIMEOUT_MAX_SECONDS"], cfg["TIMEOUT_DEFAULT_SECONDS"]


def create_room(user: User, data: dict) -> GameRoom:
    min_s, max_s, default_s = _timeout_bounds()
    room_name = validate_room_name(data.get("room_name"))
    mode = data.get("keyword_mode", KeywordMode.RANDOM.value)
    if mode not in (KeywordMode.RANDOM.value, KeywordMode.CUSTOM.value):
        raise APIError(Err.VALIDATION_ERROR, "令字模式必须为 RANDOM 或 CUSTOM")
    timeout = validate_timeout_seconds(data.get("timeout_seconds"), min_s, max_s, default_s)
    custom = None
    if mode == KeywordMode.CUSTOM.value:
        custom = validate_keyword_character(data.get("custom_keyword"), "自定义令字")
        if not poem_service.is_playable_keyword(custom):
            raise APIError(Err.INVALID_KEYWORD, f"自定义令字「{custom}」不在合法令字库中，请重新输入")
    now = utcnow()
    with room_alloc_lock():
        # 复用当前未被占用的最小房间号（已结束/解散并删除的房间号可再次使用）
        used_ids = {rid for (rid,) in db.session.query(GameRoom.id).all()}
        room_id = 1
        while room_id in used_ids:
            room_id += 1
        room = GameRoom(
            id=room_id, room_name=room_name, host_id=user.id, status=WAITING,
            keyword_mode=mode, custom_keyword=custom, timeout_seconds=timeout,
            created_at=now, updated_at=now,
        )
        db.session.add(room)
        db.session.flush()
        db.session.add(GamePlayer(room_id=room.id, user_id=user.id, joined_at=now))
        db.session.commit()
    return room


def get_room(room_id: int) -> GameRoom:
    room = db.session.get(GameRoom, room_id)
    if room is None:
        raise APIError(Err.ROOM_NOT_FOUND)
    return room


def list_rooms(user: User, page: int, page_size: int):
    """游戏大厅列表：只展示仍有一席空位的等待房间（status=WAITING 且恰好 1 人）。
    已满员等待、进行中、已结束/已解散的房间均不在大厅展示。"""
    count_sub = (
        db.session.query(
            GamePlayer.room_id.label("room_id"),
            func.count(GamePlayer.id).label("cnt"),
        )
        .group_by(GamePlayer.room_id).subquery()
    )
    query = (
        db.session.query(GameRoom)
        .join(count_sub, count_sub.c.room_id == GameRoom.id)
        .filter(GameRoom.status == WAITING, count_sub.c.cnt == 1)
    )
    total = query.count()
    rooms = (
        query.order_by(GameRoom.created_at.desc(), GameRoom.id.desc())
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    room_ids = [room.id for room in rooms]
    my_room_ids = set()
    if room_ids:
        my_room_ids = {
            rid for (rid,) in db.session.query(GamePlayer.room_id)
            .filter(GamePlayer.user_id == user.id, GamePlayer.room_id.in_(room_ids)).all()
        }
    items = []
    for room in rooms:
        host = db.session.get(User, room.host_id)
        items.append({
            "id": room.id,
            "room_name": room.room_name,
            "host": ({"id": host.id, "username": host.username,
                      "avatar_url": user_service.avatar_url_for(host)} if host else None),
            "player_count": 1,
            "max_players": 2,
            "status": room.status,
            "keyword_mode": room.keyword_mode,
            "timeout_seconds": room.timeout_seconds,
            "can_join": room.id not in my_room_ids,
            "created_at": to_iso(room.created_at),
        })
    return items, total


def join_room(user: User, room_id: int) -> GameRoom:
    with room_lock(room_id):
        room = db.session.get(GameRoom, room_id)
        if room is None:
            raise APIError(Err.ROOM_NOT_FOUND)
        exists = db.session.query(GamePlayer.id).filter_by(room_id=room_id, user_id=user.id).first()
        if exists is not None:
            return room  # 已是成员：幂等成功
        if room.status != WAITING:
            messages = {
                RoomStatus.CLOSED.value: "房间已关闭，无法加入",
                RoomStatus.FINISHED.value: "房间对局已结束，无法加入",
                RoomStatus.PLAYING.value: "房间对局已开始，无法加入",
            }
            raise APIError(Err.ROOM_NOT_WAITING, messages.get(room.status, "房间不在等待状态"))
        count = db.session.query(func.count(GamePlayer.id)).filter_by(room_id=room_id).scalar() or 0
        if count >= 2:
            raise APIError(Err.ROOM_FULL)
        db.session.add(GamePlayer(room_id=room_id, user_id=user.id, joined_at=utcnow()))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return db.session.get(GameRoom, room_id)
        room = db.session.get(GameRoom, room_id)
        socket_notify.emit_room_event(room_id, "player_joined", {
            "room_id": room_id,
            "player": {"id": user.id, "username": user.username},
            "room": serialize_room(room),
        })
        return room


def _leave_locked(room: GameRoom, user_id: int, now):
    """锁内执行成员离开。返回 (dissolved, room_snapshot)：
    - 房主离开且仍有其他玩家 → 房主移交给最早加入者，房间保留（dissolved=False）；
    - 房间已无剩余成员 → 解散：成员清空且房间记录从数据库删除（dissolved=True，
      快照在删除前生成，status=CLOSED，用于事件广播）。"""
    db.session.query(GamePlayer).filter_by(room_id=room.id, user_id=user_id).delete(
        synchronize_session=False)
    db.session.flush()
    db.session.expire(room, ["players"])
    remaining = (
        db.session.query(GamePlayer).filter_by(room_id=room.id)
        .order_by(GamePlayer.id).all()
    )
    if not remaining or all(member.user.is_bot for member in remaining):
        # 无真人剩余（含仅剩机器人）：房间自动解散，避免出现只有机器人的等待房间。
        if remaining:
            for member in remaining:
                db.session.delete(member)
            db.session.flush()
            db.session.expire(room, ["players"])
        room.status = RoomStatus.CLOSED.value
        room.updated_at = now
        db.session.flush()
        snapshot = serialize_room(room)
        db.session.delete(room)
        return True, snapshot
    if room.host_id == user_id:
        room.host_id = remaining[0].user_id
        db.session.expire(room, ["host"])
    room.updated_at = now
    db.session.flush()
    return False, serialize_room(room)


def leave_room(user: User, room_id: int) -> Optional[GameRoom]:
    with room_lock(room_id):
        room = db.session.get(GameRoom, room_id)
        if room is None:
            raise APIError(Err.ROOM_NOT_FOUND)
        if room.status == PLAYING:
            raise APIError(Err.CANNOT_LEAVE_PLAYING)
        gp = db.session.query(GamePlayer).filter_by(room_id=room_id, user_id=user.id).first()
        if gp is None:
            if room.status in (RoomStatus.CLOSED.value, RoomStatus.FINISHED.value):
                return room  # 遗留状态兼容：幂等
            raise APIError(Err.NOT_IN_ROOM)
        now = utcnow()
        if room.status == WAITING:
            dissolved, snapshot = _leave_locked(room, user.id, now)
            db.session.commit()
            socket_notify.emit_room_event(room_id, "player_left", {
                "room_id": room_id, "user_id": user.id, "room": snapshot,
            })
            socket_notify.leave_user_from_room_channel(user.id, room_id)
            if dissolved:
                socket_notify.close_room_channel(room_id)
            return None if dissolved else db.session.get(GameRoom, room_id)
        # 遗留 FINISHED 状态房间：仅移除成员记录
        db.session.delete(gp)
        room.updated_at = now
        db.session.commit()
        room = db.session.get(GameRoom, room_id)
        socket_notify.emit_room_event(room_id, "player_left", {
            "room_id": room_id, "user_id": user.id, "room": serialize_room(room),
        })
        socket_notify.leave_user_from_room_channel(user.id, room_id)
        return room


def cleanup_member_if_disconnected(user_id: int, room_id: int) -> bool:
    """Socket 断线宽限期结束后调用：若用户已无任何在线连接且仍在等待房间中，
    则按离开处理（房主移交 / 无剩余玩家时房间自动解散并删除）。"""
    if socket_notify.sids_for_user(user_id):
        return False
    with room_lock(room_id):
        room = db.session.get(GameRoom, room_id)
        if room is None or room.status != WAITING:
            return False
        gp = db.session.query(GamePlayer).filter_by(room_id=room_id, user_id=user_id).first()
        if gp is None:
            return False
        if socket_notify.sids_for_user(user_id):
            return False  # 宽限期内已重连
        now = utcnow()
        dissolved, snapshot = _leave_locked(room, user_id, now)
        db.session.commit()
        socket_notify.emit_room_event(room_id, "player_left", {
            "room_id": room_id, "user_id": user_id, "room": snapshot,
        })
        return True


def update_room(user: User, room_id: int, data: dict) -> GameRoom:
    min_s, max_s, default_s = _timeout_bounds()
    with room_lock(room_id):
        room = db.session.get(GameRoom, room_id)
        if room is None:
            raise APIError(Err.ROOM_NOT_FOUND)
        if room.host_id != user.id:
            raise APIError(Err.NOT_ROOM_HOST)
        if room.status != WAITING:
            raise APIError(Err.ROOM_NOT_WAITING, "游戏开始后不可修改房间配置")

        if data.get("room_name") is not None:
            room.room_name = validate_room_name(data["room_name"])
        if data.get("timeout_seconds") is not None:
            room.timeout_seconds = validate_timeout_seconds(
                data["timeout_seconds"], min_s, max_s, default_s)
        mode = data.get("keyword_mode")
        if mode is None:
            mode = room.keyword_mode
        if mode not in (KeywordMode.RANDOM.value, KeywordMode.CUSTOM.value):
            raise APIError(Err.VALIDATION_ERROR, "令字模式必须为 RANDOM 或 CUSTOM")
        if mode == KeywordMode.CUSTOM.value:
            raw_custom = data.get("custom_keyword")
            custom = raw_custom if raw_custom is not None else room.custom_keyword
            char = validate_keyword_character(custom, "自定义令字")
            if not poem_service.is_playable_keyword(char):
                raise APIError(Err.INVALID_KEYWORD, f"自定义令字「{char}」不在合法令字库中，请重新输入")
            room.keyword_mode = KeywordMode.CUSTOM.value
            room.custom_keyword = char
        else:
            room.keyword_mode = KeywordMode.RANDOM.value
            room.custom_keyword = None
        if data.get("bot_difficulty") is not None:
            from app.services import bot_service

            room.bot_difficulty = bot_service.normalize_bot_difficulty(data["bot_difficulty"])

        room.updated_at = utcnow()
        db.session.commit()
        room = db.session.get(GameRoom, room_id)
        socket_notify.emit_room_event(room_id, "room_updated", {
            "room_id": room_id, "room": serialize_room(room),
        })
        return room


def start_game(user: User, room_id: int) -> dict:
    with room_lock(room_id):
        room = db.session.get(GameRoom, room_id)
        if room is None:
            raise APIError(Err.ROOM_NOT_FOUND)
        if room.host_id != user.id:
            raise APIError(Err.NOT_ROOM_HOST)
        if room.status == PLAYING:
            existing = (
                db.session.query(Game)
                .filter_by(room_id=room_id, status=GameStatus.PLAYING.value)
                .order_by(Game.id.desc()).first()
            )
            if existing is not None:  # 重复点击/重试：幂等返回已开始的对局
                return {"game_id": existing.id,
                        "game": game_service.build_game_started_payload(existing)}
            raise APIError(Err.ROOM_NOT_WAITING)
        if room.status != WAITING:
            raise APIError(Err.ROOM_NOT_WAITING, "房间不在等待状态")

        players = (
            db.session.query(GamePlayer).filter_by(room_id=room_id)
            .order_by(GamePlayer.id).all()
        )
        if len(players) != 2:
            raise APIError(Err.NOT_ENOUGH_PLAYERS)

        if room.keyword_mode == KeywordMode.CUSTOM.value:
            keyword = validate_keyword_character(room.custom_keyword, "自定义令字")
            if not poem_service.is_playable_keyword(keyword):
                raise APIError(Err.INVALID_KEYWORD, f"自定义令字「{keyword}」不在合法令字库中，请重新输入")
        else:
            keyword = poem_service.get_random_playable_keyword()

        now = utcnow()
        deadline = now + timedelta(seconds=room.timeout_seconds)
        result = db.session.execute(
            update(GameRoom)
            .where(GameRoom.id == room_id, GameRoom.status == WAITING)
            .values(status=PLAYING, updated_at=now)
        )
        if result.rowcount != 1:
            db.session.rollback()
            existing = (
                db.session.query(Game)
                .filter_by(room_id=room_id, status=GameStatus.PLAYING.value)
                .order_by(Game.id.desc()).first()
            )
            if existing is not None:
                return {"game_id": existing.id,
                        "game": game_service.build_game_started_payload(existing)}
            raise APIError(Err.ROOM_NOT_WAITING)

        p1_id, p2_id = players[0].user_id, players[1].user_id
        first_player = secrets.choice([p1_id, p2_id])
        has_bot = any(bool(getattr(gp.user, "is_bot", False)) for gp in players)
        bot_difficulty = (
            room.bot_difficulty
            if room.bot_difficulty in (BotDifficulty.EASY.value, BotDifficulty.NORMAL.value,
                                       BotDifficulty.HARD.value)
            else BotDifficulty.NORMAL.value
        ) if has_bot else None
        game = Game(
            room_id=room_id, room_name=room.room_name, keyword=keyword,
            bot_difficulty=bot_difficulty,
            player1_id=p1_id, player2_id=p2_id,
            current_player_id=first_player, status=GameStatus.PLAYING.value,
            timeout_seconds=room.timeout_seconds, turn_number=1,
            turn_started_at=now, turn_deadline=deadline,
            started_at=now, created_at=now,
        )
        db.session.add(game)
        db.session.commit()

        payload = game_service.build_game_started_payload(game)
        socket_notify.emit_room_event(room_id, "game_started", payload)
        socket_notify.join_user_sids_to_channel([p1_id, p2_id], socket_notify.game_channel(game.id))
        game_service.schedule_bot_move_if_needed(game.id)
        return {"game_id": game.id, "game": payload}


def rematch_room(user: User, game_id: int) -> dict:
    """对局结束后点击“再来一局”：复用原房间进入等待状态，由房主手动开始下一局。

    - 房间内保留仍在房间的真人玩家；人机对局残留的机器人成员会被移出，不会自动邀请/开局；
    - 若其他玩家已在房间中点击开始并进入对局，则幂等返回进行中的对局；
    - 房间已解散或当前用户已离开房间时返回对应业务错误。
    """
    game = db.session.get(Game, game_id)
    if game is None:
        raise APIError(Err.GAME_NOT_FOUND)
    if user.id not in (game.player1_id, game.player2_id):
        raise APIError(Err.NOT_GAME_PARTICIPANT)
    room_id = game.room_id
    with room_lock(room_id):
        game = db.session.get(Game, game_id)
        if game is None:
            raise APIError(Err.GAME_NOT_FOUND)
        if game.status != GameStatus.FINISHED.value:
            raise APIError(Err.GAME_NOT_PLAYING, "对局尚未结束")
        room = db.session.get(GameRoom, room_id)
        if room is None:
            raise APIError(Err.ROOM_NOT_FOUND, "房间已解散，无法再来一局")
        # 房间号可能已被新房间复用：若当前房间创建时间晚于本局结束时间，则原房间已结束
        if game.finished_at and room.created_at and room.created_at > game.finished_at:
            raise APIError(Err.ROOM_NOT_FOUND, "原房间已结束，无法再来一局")
        member = (
            db.session.query(GamePlayer.id)
            .filter_by(room_id=room_id, user_id=user.id).first()
        )
        if member is None:
            raise APIError(Err.NOT_IN_ROOM, "你已离开当前房间")

        if room.status == PLAYING:
            existing = (
                db.session.query(Game)
                .filter_by(room_id=room_id, status=GameStatus.PLAYING.value)
                .order_by(Game.id.desc()).first()
            )
            if existing is not None:
                return {
                    "started": True, "game_id": existing.id,
                    "game": game_service.build_game_started_payload(existing),
                    "room": serialize_room(room),
                }
            raise APIError(Err.ROOM_NOT_WAITING, "房间不在等待状态")
        if room.status != WAITING:
            raise APIError(Err.ROOM_NOT_WAITING, "房间不在等待状态")

        now = utcnow()
        # 人机对局结束后机器人不再留在房间；再来一局只保留真人成员
        bot_members = (
            db.session.query(GamePlayer)
            .join(User, User.id == GamePlayer.user_id)
            .filter(GamePlayer.room_id == room_id, User.is_bot.is_(True)).all()
        )
        changed = bool(bot_members)
        for gp in bot_members:
            db.session.delete(gp)
        if bot_members:
            db.session.flush()
            db.session.expire(room, ["players"])
        if room.bot_difficulty is not None:
            room.bot_difficulty = None
            changed = True
        remaining = (
            db.session.query(GamePlayer).filter_by(room_id=room_id)
            .order_by(GamePlayer.id).all()
        )
        if not remaining:
            db.session.rollback()
            raise APIError(Err.NOT_IN_ROOM)
        remaining_ids = [gp.user_id for gp in remaining]
        if room.host_id not in remaining_ids:
            room.host_id = remaining_ids[0]
            changed = True
        if changed:
            room.updated_at = now
        db.session.commit()
        room = db.session.get(GameRoom, room_id)
        room_payload = serialize_room(room)
        # 通知仍在结果页的其他玩家一起回到等待房间（不会自动开局/不会自动邀请机器人）
        socket_notify.emit_room_event(room_id, "rematch_requested", {
            "room_id": room_id, "room": room_payload, "requested_by": user.id,
        })
        return {
            "started": False, "game_id": None, "game": None, "room": room_payload,
        }


def serialize_room_for_sync(room_id: int) -> Optional[dict]:
    room = db.session.get(GameRoom, room_id)
    return serialize_room(room) if room else None
