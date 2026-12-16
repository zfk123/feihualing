"""人机对战服务：创建机器人用户（随机风雅昵称）、自动入座、选句自动应战。"""
import logging
import secrets
from typing import Optional
from uuid import uuid4

from sqlalchemy import func
from werkzeug.security import generate_password_hash

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import Game, GameMove, GamePlayer, GameRoom, Keyword, PoemLine, PoemLineKeyword, User
from app.models.enums import GameStatus, RoomStatus
from app.services import socket_notify
from app.utils.clock import utcnow
from app.utils.locking import room_lock

logger = logging.getLogger(__name__)

# 与诗词相关的风雅昵称池（重名时追加数字后缀）
BOT_NAME_POOL = [
    "青莲居士", "少陵野老", "摩诘居士", "东坡居士", "易安居士", "香山居士",
    "六一居士", "白石道人", "稼轩居士", "清真居士", "淮海居士", "后山居士",
    "山谷道人", "鹿门居士", "樊川居士", "昌谷居士", "玉溪生", "樊南生",
    "烟波钓徒", "江湖散人", "天随子", "五柳先生", "靖节先生", "半山老人",
    "临川先生", "醉翁", "放翁", "石湖居士", "诚斋先生", "沧浪渔隐",
    "云林居士", "梅花屋主", "东篱居士", "蒲江词客", "碧山词人", "竹山先生",
    "草窗词人", "梦窗词人", "花外词人", "玉田词人", "浣花溪客", "辋川主人",
]

WAITING = RoomStatus.WAITING.value
PLAYING = GameStatus.PLAYING.value


def _pick_bot_username() -> str:
    pool = list(BOT_NAME_POOL)
    while pool:
        base = pool.pop(secrets.randbelow(len(pool)))
        exists = db.session.query(User.id).filter_by(username=base).first()
        if exists is None:
            return base
    for base in BOT_NAME_POOL:
        for n in range(2, 100):
            name = f"{base}{n}"
            if db.session.query(User.id).filter_by(username=name).first() is None:
                return name
    raise APIError(Err.CONFLICT, "机器人昵称池已用尽")


def _create_bot_user() -> User:
    now = utcnow()
    bot = User(
        username=_pick_bot_username(),
        password_hash=generate_password_hash(secrets.token_urlsafe(32)),
        token_version=1,
        is_active=True,
        is_bot=True,
        created_at=now,
        updated_at=now,
    )
    db.session.add(bot)
    db.session.flush()
    return bot


def add_bot_to_room(user: User, room_id: int) -> GameRoom:
    """房主邀请一名随机机器人入座（仅等待中的房间；已有机器人时幂等返回）。"""
    from app.services.room_service import serialize_room

    with room_lock(room_id):
        room = db.session.get(GameRoom, room_id)
        if room is None:
            raise APIError(Err.ROOM_NOT_FOUND)
        if room.host_id != user.id:
            raise APIError(Err.NOT_ROOM_HOST)
        if room.status != WAITING:
            raise APIError(Err.ROOM_NOT_WAITING, "仅等待中的房间可以邀请机器人")
        members = (
            db.session.query(GamePlayer).filter_by(room_id=room_id)
            .order_by(GamePlayer.id).all()
        )
        if any(member.user.is_bot for member in members):
            return room  # 已有机器人入座：幂等
        if len(members) >= 2:
            raise APIError(Err.ROOM_FULL, "房间人数已满，无法邀请机器人")
        bot = _create_bot_user()
        db.session.add(GamePlayer(room_id=room_id, user_id=bot.id, joined_at=utcnow()))
        db.session.commit()
        room = db.session.get(GameRoom, room_id)
        socket_notify.emit_room_event(room_id, "player_joined", {
            "room_id": room_id,
            "player": {"id": bot.id, "username": bot.username, "is_bot": True},
            "room": serialize_room(room),
        })
        return room


def choose_bot_line(game: Game) -> Optional[str]:
    """为机器人挑选一句包含令字、本局未使用过的真实诗句（original_text 原样提交）。"""
    from app.services import game_service

    used_ids = game_service._used_line_ids(game.id)
    used_texts = {
        t for (t,) in db.session.query(GameMove.matched_text).filter(
            GameMove.game_id == game.id, GameMove.is_valid.is_(True),
            GameMove.matched_text.isnot(None),
        ).all()
    }
    query = (
        db.session.query(PoemLine.original_text)
        .join(PoemLineKeyword, PoemLineKeyword.poem_line_id == PoemLine.id)
        .join(Keyword, Keyword.id == PoemLineKeyword.keyword_id)
        .filter(Keyword.character == game.keyword)
    )
    if used_ids:
        query = query.filter(~PoemLine.id.in_(used_ids))
    if used_texts:
        query = query.filter(~PoemLine.match_text.in_(used_texts))
    row = query.order_by(func.random()).first()
    return row[0] if row else None


def perform_bot_move(game_id: int) -> bool:
    """若当前行动玩家是机器人则自动落子（无可用诗句时认输）。返回是否执行了动作。"""
    from app.services import game_service

    game = db.session.get(Game, game_id)
    if game is None or game.status != PLAYING:
        return False
    bot = db.session.get(User, game.current_player_id)
    if bot is None or not bot.is_bot:
        return False
    if utcnow() > game.turn_deadline:
        return False  # 已超时：交由超时机制结算

    line = choose_bot_line(game)
    try:
        if line is None:
            game_service.resign_game(bot, game_id, str(uuid4()))
            logger.info("机器人 %s 已无可用诗句，选择认输 game_id=%s", bot.username, game_id)
        else:
            game_service.submit_poem(bot, game_id, line, str(uuid4()))
            logger.info("机器人 %s 提交诗句「%s」game_id=%s", bot.username, line.strip(), game_id)
        return True
    except APIError as exc:
        db.session.rollback()
        logger.info("机器人落子被跳过 game_id=%s: %s", game_id, exc.message)
        return False
    except Exception:  # noqa: BLE001
        db.session.rollback()
        logger.exception("机器人落子异常 game_id=%s", game_id)
        return False
