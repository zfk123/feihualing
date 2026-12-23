"""对局服务：提交诗句、主动放弃、超时结算与完整对局序列化。

并发与一致性要点（见 docs/ARCHITECTURE.md §6/§7）：
- 同一对局的动作在对局锁内串行化；真正保障是事务内条件 UPDATE（CAS）。
- 所有结束路径遵守"仅 PLAYING 可结算一次"：条件 UPDATE rowcount==1 才写后续副作用并广播。
- 惰性超时检查先于"是否当前玩家"，迟到提交先结算 TIMEOUT 并拒绝提交。
- 幂等：submit/resign 以 (user_id, request_id) 唯一记录首次响应快照，重放直接返回。
"""
import json
import logging
from datetime import timedelta
from typing import Iterator, List, Optional, Set

from flask import current_app
from sqlalchemy import and_, delete, or_, update

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import (
    Game, GameMove, GameRoom, GamePlayer, IdempotencyRecord, Mistake, Poem, PoemLine, User,
)
from app.models.enums import EndReason, GameStatus, MistakeErrorType, RoomStatus
from app.services import poem_service, socket_notify, user_service
from app.utils.clock import to_iso, to_ms, utcnow
from app.utils.locking import game_lock
from app.utils.text_norm import normalize_input
from app.utils.validators import validate_request_id

logger = logging.getLogger(__name__)

PLAYING = GameStatus.PLAYING.value
FINISHED = GameStatus.FINISHED.value

_ERROR_REASONS = {
    MistakeErrorType.POEM_NOT_FOUND.value: "诗句不存在于诗词库中",
    MistakeErrorType.KEYWORD_MISSING.value: "诗句不包含本局令字「{keyword}」",
    MistakeErrorType.DUPLICATE.value: "诗句已在本局使用过",
}

_MISTAKE_TO_END_REASON = {
    MistakeErrorType.POEM_NOT_FOUND.value: EndReason.INVALID_POEM.value,
    MistakeErrorType.KEYWORD_MISSING.value: EndReason.MISSING_KEYWORD.value,
    MistakeErrorType.DUPLICATE.value: EndReason.DUPLICATE_POEM.value,
}


def _envelope(data) -> dict:
    return {"code": 0, "message": "success", "data": data}


def error_reason_for(error_type: Optional[str], keyword: str) -> Optional[str]:
    if error_type is None:
        return None
    template = _ERROR_REASONS.get(error_type)
    return template.format(keyword=keyword) if template else None


# ---------- 序列化 ----------

def _user_brief(user_id: int) -> Optional[dict]:
    user = db.session.get(User, user_id)
    if user is None:
        return None
    return {"id": user.id, "username": user.username,
            "avatar_url": user_service.avatar_url_for(user),
            "is_bot": bool(getattr(user, "is_bot", False))}


def serialize_move(move: GameMove, keyword: str) -> dict:
    poem = None
    display_text = None
    if move.poem_line_id:
        start = db.session.get(PoemLine, move.poem_line_id)
        if start is not None:
            end = db.session.get(PoemLine, move.end_line_id) if move.end_line_id else start
            poem_obj = db.session.get(Poem, start.poem_id)
            if poem_obj is not None:
                poem = {"id": poem_obj.id, "title": poem_obj.title,
                        "author": poem_obj.author, "dynasty": poem_obj.dynasty}
            if end is not None and end.poem_id == start.poem_id and end.line_index >= start.line_index:
                span = (
                    db.session.query(PoemLine)
                    .filter(PoemLine.poem_id == start.poem_id,
                            PoemLine.line_index >= start.line_index,
                            PoemLine.line_index <= end.line_index)
                    .order_by(PoemLine.line_index).all()
                )
                display_text = "".join(line.original_text for line in span)
    return {
        "id": move.id,
        "player_id": move.player_id,
        "player": _user_brief(move.player_id),
        "submitted_text": move.submitted_text,
        "normalized_text": move.normalized_text,
        "matched_text": move.matched_text,
        "is_valid": bool(move.is_valid),
        "error_type": move.error_type,
        "error_reason": error_reason_for(move.error_type, keyword) if not move.is_valid else None,
        "poem_line_id": move.poem_line_id,
        "line_count": move.line_count,
        "poem": poem,
        "display_text": display_text,
        "turn_number": move.turn_number,
        "submitted_at": to_iso(move.submitted_at),
    }


def serialize_game_detail(game: Game) -> dict:
    now = utcnow()
    moves = db.session.query(GameMove).filter_by(game_id=game.id).order_by(GameMove.id).all()
    duration = None
    if game.finished_at and game.started_at:
        duration = int((game.finished_at - game.started_at).total_seconds())
    return {
        "id": game.id,
        "room_id": game.room_id,
        "room_name": game.room_name or None,
        "keyword": game.keyword,
        "bot_difficulty": game.bot_difficulty,
        "status": game.status,
        "player1": _user_brief(game.player1_id),
        "player2": _user_brief(game.player2_id),
        "current_player_id": game.current_player_id,
        "turn_number": game.turn_number,
        "timeout_seconds": game.timeout_seconds,
        "turn_started_at": to_iso(game.turn_started_at),
        "turn_deadline": to_iso(game.turn_deadline),
        "turn_deadline_ms": to_ms(game.turn_deadline),
        "winner_id": game.winner_id,
        "loser_id": game.loser_id,
        "end_reason": game.end_reason,
        "started_at": to_iso(game.started_at),
        "finished_at": to_iso(game.finished_at),
        "duration_seconds": duration,
        "created_at": to_iso(game.created_at),
        "server_time": to_iso(now),
        "server_time_ms": to_ms(now),
        "moves": [serialize_move(move, game.keyword) for move in moves],
    }


def build_game_started_payload(game: Game) -> dict:
    p1 = _user_brief(game.player1_id)
    p2 = _user_brief(game.player2_id)
    return {
        "id": game.id,
        "game_id": game.id,
        "room_id": game.room_id,
        "room_name": game.room_name or None,
        "keyword": game.keyword,
        "bot_difficulty": game.bot_difficulty,
        "players": [p1, p2],
        "player1": p1,
        "player2": p2,
        "current_player_id": game.current_player_id,
        "timeout_seconds": game.timeout_seconds,
        "turn_number": game.turn_number,
        "turn_started_at": to_iso(game.turn_started_at),
        "turn_deadline": to_iso(game.turn_deadline),
        "turn_deadline_ms": to_ms(game.turn_deadline),
        "started_at": to_iso(game.started_at),
    }


# ---------- 内部事务/广播辅助 ----------

def _refresh_game(game_id: int) -> Game:
    game = db.session.get(Game, game_id)
    if game is not None:
        db.session.expire(game)
    return db.session.get(Game, game_id)


def _apply_settlement(game: Game, *, reason: str, loser_id: int, now, expect_turn: Optional[int] = None) -> bool:
    """事务内调用：条件 UPDATE 把 PLAYING → FINISHED（只允许成功一次）。"""
    if loser_id == game.player1_id:
        winner_id = game.player2_id
    elif loser_id == game.player2_id:
        winner_id = game.player1_id
    else:
        raise ValueError("loser_id 不属于本局")
    stmt = update(Game).where(Game.id == game.id, Game.status == PLAYING)
    if expect_turn is not None:
        stmt = stmt.where(Game.turn_number == expect_turn)
    result = db.session.execute(stmt.values(
        status=FINISHED, winner_id=winner_id, loser_id=loser_id,
        end_reason=reason, finished_at=now,
    ))
    if result.rowcount != 1:
        return False
    # 对局结束后保留房间用于“再来一局”：移除机器人成员，房间回到等待状态；
    # 仍在房间内的真人玩家保留成员关系；若无真人剩余则删除房间（房间号可被复用）。
    room = db.session.get(GameRoom, game.room_id)
    if room is not None:
        bot_user_ids = [
            row[0] for row in (
                db.session.query(GamePlayer.user_id)
                .join(User, User.id == GamePlayer.user_id)
                .filter(GamePlayer.room_id == game.room_id, User.is_bot.is_(True)).all()
            )
        ]
        if bot_user_ids:
            db.session.query(GamePlayer).filter(
                GamePlayer.room_id == game.room_id,
                GamePlayer.user_id.in_(bot_user_ids),
            ).delete(synchronize_session=False)
        remaining = (
            db.session.query(GamePlayer).filter_by(room_id=game.room_id)
            .order_by(GamePlayer.id).all()
        )
        if remaining:
            room.status = RoomStatus.WAITING.value
            room.bot_difficulty = None
            room.updated_at = now
            remaining_user_ids = [gp.user_id for gp in remaining]
            if room.host_id not in remaining_user_ids:
                room.host_id = remaining_user_ids[0]
        else:
            db.session.execute(delete(GameRoom).where(GameRoom.id == room.id))
    return True


def _broadcast_timeout(payload: dict) -> None:
    gid = payload["id"]
    socket_notify.emit_game_event(gid, "game_timeout", {
        "game_id": gid, "loser_id": payload["loser_id"], "winner_id": payload["winner_id"],
        "end_reason": payload["end_reason"], "finished_at": payload["finished_at"], "game": payload,
    })
    socket_notify.emit_game_event(gid, "game_finished", {"game_id": gid, "game": payload})


def _broadcast_resigned(payload: dict) -> None:
    gid = payload["id"]
    socket_notify.emit_game_event(gid, "player_resigned", {
        "game_id": gid, "loser_id": payload["loser_id"], "winner_id": payload["winner_id"],
        "end_reason": payload["end_reason"], "finished_at": payload["finished_at"], "game": payload,
    })
    socket_notify.emit_game_event(gid, "game_finished", {"game_id": gid, "game": payload})


def _broadcast_poem_loss(payload: dict, detail: dict) -> None:
    gid = payload["id"]
    socket_notify.emit_game_event(gid, "poem_rejected", {
        "game_id": gid, "player_id": detail["player_id"],
        "error_type": detail["error_type"], "error_reason": detail["error_reason"],
        "submitted_text": detail["submitted_text"], "game_finished": True,
    })
    socket_notify.emit_game_event(gid, "game_finished", {"game_id": gid, "game": payload})


def _get_idempotency(user_id: int, request_id: str) -> Optional[IdempotencyRecord]:
    return (
        db.session.query(IdempotencyRecord)
        .filter_by(user_id=user_id, request_id=request_id).first()
    )


def _add_idempotency(user_id: int, request_id: str, endpoint: str, game_id: int,
                     envelope: dict, now) -> None:
    db.session.add(IdempotencyRecord(
        user_id=user_id, request_id=request_id, endpoint=endpoint, game_id=game_id,
        response_json=json.dumps(envelope, ensure_ascii=False), created_at=now,
    ))


def _ensure_participant(game: Game, user: User) -> None:
    if user.id not in (game.player1_id, game.player2_id):
        raise APIError(Err.NOT_GAME_PARTICIPANT)


# ---------- 判重 ----------

def _used_line_ids(game_id: int) -> Set[int]:
    moves = (
        db.session.query(GameMove.poem_line_id, GameMove.end_line_id)
        .filter(GameMove.game_id == game_id, GameMove.is_valid.is_(True),
                GameMove.poem_line_id.isnot(None))
        .all()
    )
    used: Set[int] = set()
    for start_id, end_id in moves:
        used.add(start_id)
        if end_id and end_id != start_id:
            used.add(end_id)
            start = db.session.get(PoemLine, start_id)
            end = db.session.get(PoemLine, end_id)
            if start and end and start.poem_id == end.poem_id and end.line_index > start.line_index + 1:
                ids = (
                    db.session.query(PoemLine.id)
                    .filter(PoemLine.poem_id == start.poem_id,
                            PoemLine.line_index > start.line_index,
                            PoemLine.line_index < end.line_index)
                    .all()
                )
                used.update(i for (i,) in ids)
    return used


def _is_duplicate(game_id: int, match: dict) -> bool:
    same_text = (
        db.session.query(GameMove.id)
        .filter(GameMove.game_id == game_id, GameMove.is_valid.is_(True),
                GameMove.matched_text == match["matched_text"])
        .first()
    )
    if same_text is not None:
        return True
    return not set(match["span_line_ids"]).isdisjoint(_used_line_ids(game_id))


# ---------- 时间与超时 ----------

def _is_expired(game: Game, now) -> bool:
    # 全系统统一超时谓词：now > turn_deadline
    return game.status == PLAYING and now > game.turn_deadline


def _settle_timeout_locked(game: Game, now) -> Optional[dict]:
    """在当前事务内把已超时对局结算为 TIMEOUT（不 commit、不广播）。返回结算后的详情；并发失败返回 None。"""
    ok = _apply_settlement(game, reason=EndReason.TIMEOUT.value,
                           loser_id=game.current_player_id, now=now)
    if not ok:
        return None
    db.session.flush()
    return serialize_game_detail(_refresh_game(game.id))


def settle_timeout_if_expired(game_id: int, now=None) -> Optional[dict]:
    """独立结算一个已超时的对局（sweeper / 惰性检查入口之一）。已广播并提交。"""
    now = now or utcnow()
    with game_lock(game_id):
        game = db.session.get(Game, game_id)
        if game is None or game.status != PLAYING or now <= game.turn_deadline:
            return None
        payload = _settle_timeout_locked(game, now)
        if payload is None:
            db.session.rollback()
            return None
        db.session.commit()
        _broadcast_timeout(payload)
        return payload


def sweep_expired(now=None) -> int:
    """扫描并结算所有到期对局（后台 sweeper 每次 tick 调用；也可测试直接调用）。"""
    now = now or utcnow()
    game_ids = [
        gid for (gid,) in db.session.query(Game.id)
        .filter(Game.status == PLAYING, Game.turn_deadline < now).all()
    ]
    # 先结束本次读取事务，再逐个进入对局锁结算，避免持事务等待锁
    db.session.remove()
    settled = 0
    for gid in game_ids:
        try:
            if settle_timeout_if_expired(gid, now) is not None:
                settled += 1
        except Exception:  # noqa: BLE001
            db.session.rollback()
            logger.exception("结算超时对局失败 game_id=%s", gid)
    return settled


# ---------- 提交诗句 ----------

def submit_poem(user: User, game_id: int, content, request_id) -> dict:
    request_id = validate_request_id(request_id)
    if content is None:
        raise APIError(Err.VALIDATION_ERROR, "提交内容不能为空")
    if not isinstance(content, str):
        raise APIError(Err.VALIDATION_ERROR, "提交内容必须为字符串")

    with game_lock(game_id):
        existing = _get_idempotency(user.id, request_id)
        if existing is not None:
            return json.loads(existing.response_json)

        game = db.session.get(Game, game_id)
        if game is None:
            raise APIError(Err.GAME_NOT_FOUND)
        _ensure_participant(game, user)
        now = utcnow()

        # 惰性超时检查（先于"是否当前玩家"）：迟到提交必须被拒绝且不记错题
        if _is_expired(game, now):
            payload = _settle_timeout_locked(game, now)
            if payload is None:
                db.session.rollback()
                fresh = _refresh_game(game_id)
                if fresh is None:
                    raise APIError(Err.GAME_NOT_FOUND)
                payload = serialize_game_detail(fresh)
            else:
                data = {"valid": False, "error_type": EndReason.TIMEOUT.value,
                        "error_reason": "回合超时，本局结束", "game": payload}
                envelope = _envelope(data)
                _add_idempotency(user.id, request_id, "submit", game_id, envelope, now)
                db.session.commit()
                _broadcast_timeout(payload)
                return envelope
            # 已被并发结算：返回已结束状态（不记幂等）
            raise APIError(Err.GAME_NOT_PLAYING, data={"game": payload})

        if game.status != PLAYING:
            raise APIError(Err.GAME_NOT_PLAYING)
        if game.current_player_id != user.id:
            raise APIError(Err.NOT_YOUR_TURN)

        normalized_input, match_text = normalize_input(content)
        if not match_text:
            raise APIError(Err.VALIDATION_ERROR, "提交内容不能为空")
        if (len(content) > current_app.config["MAX_SUBMIT_RAW_CHARS"]
                or len(match_text) > current_app.config["MAX_SUBMIT_HANZI"]):
            raise APIError(Err.VALIDATION_ERROR, "提交内容过长，请只提交一句或同一作品中连续的几句诗")

        opponent_id = game.player2_id if user.id == game.player1_id else game.player1_id

        match = poem_service.find_line_match(match_text)
        mistake_type = None
        error_reason = None
        span = None
        if match is None:
            mistake_type = MistakeErrorType.POEM_NOT_FOUND.value
            error_reason = error_reason_for(mistake_type, game.keyword)
        elif game.keyword not in match_text:
            mistake_type = MistakeErrorType.KEYWORD_MISSING.value
            error_reason = error_reason_for(mistake_type, game.keyword)
            span = match
        elif _is_duplicate(game.id, match):
            mistake_type = MistakeErrorType.DUPLICATE.value
            error_reason = error_reason_for(mistake_type, game.keyword)
            span = match
        else:
            span = match

        if mistake_type is None:
            return _apply_valid_submit(user, game, content, normalized_input, match,
                                       request_id, now, opponent_id)
        return _apply_invalid_submit(user, game, content, normalized_input, span,
                                     mistake_type, error_reason, request_id, now)


def _apply_valid_submit(user: User, game: Game, content: str, normalized_input: str,
                        match: dict, request_id: str, now, opponent_id: int) -> dict:
    # 注意：ORM 会按 evaluate 策略自动同步 execute(update) 改过的内存属性，
    # 因此先取出当前回合数，再执行条件 UPDATE。
    old_turn = game.turn_number
    new_turn = old_turn + 1
    new_deadline = now + timedelta(seconds=game.timeout_seconds)
    result = db.session.execute(
        update(Game)
        .where(Game.id == game.id, Game.status == PLAYING,
               Game.turn_number == old_turn,
               Game.current_player_id == user.id)
        .values(current_player_id=opponent_id, turn_number=new_turn,
                turn_started_at=now, turn_deadline=new_deadline)
    )
    if result.rowcount != 1:
        db.session.rollback()
        fresh = _refresh_game(game.id)
        if fresh is None:
            raise APIError(Err.GAME_NOT_FOUND)
        if fresh.status != PLAYING:
            raise APIError(Err.GAME_NOT_PLAYING)
        raise APIError(Err.NOT_YOUR_TURN)

    move = GameMove(
        game_id=game.id, player_id=user.id,
        poem_line_id=match["poem_line_id"], end_line_id=match["end_line_id"],
        line_count=match["line_count"], submitted_text=content,
        normalized_text=normalized_input, matched_text=match["matched_text"],
        valid_text_key=match["matched_text"],
        turn_number=old_turn, submitted_at=now, is_valid=True,
        error_type=None, request_id=request_id,
    )
    db.session.add(move)
    db.session.flush()

    move_payload = serialize_move(move, game.keyword)
    data = {
        "valid": True,
        "move": move_payload,
        "game": {
            "id": game.id, "turn_number": new_turn, "current_player_id": opponent_id,
            "turn_deadline": to_iso(new_deadline), "turn_deadline_ms": to_ms(new_deadline),
            "server_time_ms": to_ms(now),
        },
    }
    envelope = _envelope(data)
    _add_idempotency(user.id, request_id, "submit", game.id, envelope, now)
    db.session.commit()

    socket_notify.emit_game_event(game.id, "poem_submitted", {
        "game_id": game.id, "move": move_payload, "next_player_id": opponent_id,
        "current_player_id": opponent_id, "turn_number": new_turn,
        "turn_deadline": to_iso(new_deadline), "turn_deadline_ms": to_ms(new_deadline),
    })
    socket_notify.emit_game_event(game.id, "turn_changed", {
        "game_id": game.id, "previous_player_id": user.id,
        "current_player_id": opponent_id, "turn_number": new_turn,
        "turn_deadline": to_iso(new_deadline), "turn_deadline_ms": to_ms(new_deadline),
    })
    socket_notify.emit_game_event(game.id, "countdown_update", {
        "game_id": game.id, "current_player_id": opponent_id, "turn_number": new_turn,
        "turn_deadline": to_iso(new_deadline), "turn_deadline_ms": to_ms(new_deadline),
    })
    schedule_bot_move_if_needed(game.id)
    return envelope


def schedule_bot_move_if_needed(game_id: int) -> None:
    """若当前行动玩家是机器人，则调度其延时自动落子（人机对战）。"""
    try:
        game = db.session.get(Game, game_id)
        if game is None or game.status != PLAYING:
            return
        player = db.session.get(User, game.current_player_id)
        if player is None or not getattr(player, "is_bot", False):
            return
        from app import bot_scheduler
        bot_scheduler.schedule_bot_move(current_app._get_current_object(), game_id)
    except Exception:  # noqa: BLE001
        logger.exception("调度机器人落子失败 game_id=%s", game_id)


def _apply_invalid_submit(user: User, game: Game, content: str, normalized_input: str,
                          span: Optional[dict], mistake_type: str, error_reason: str,
                          request_id: str, now) -> dict:
    end_reason = _MISTAKE_TO_END_REASON[mistake_type]
    move = GameMove(
        game_id=game.id, player_id=user.id,
        poem_line_id=span["poem_line_id"] if span else None,
        end_line_id=span["end_line_id"] if span else None,
        line_count=span["line_count"] if span else 0,
        submitted_text=content, normalized_text=normalized_input,
        matched_text=span["matched_text"] if span else None,
        valid_text_key=None,
        turn_number=game.turn_number, submitted_at=now, is_valid=False,
        error_type=mistake_type, request_id=request_id,
    )
    db.session.add(move)
    mistake = Mistake(
        user_id=user.id, game_id=game.id, keyword=game.keyword,
        original_input=content, normalized_input=normalized_input,
        error_type=mistake_type, error_reason=error_reason,
        poem_line_id=span["poem_line_id"] if span else None,
        request_id=request_id, created_at=now,
    )
    db.session.add(mistake)

    if not _apply_settlement(game, reason=end_reason, loser_id=user.id, now=now,
                             expect_turn=game.turn_number):
        db.session.rollback()
        fresh = _refresh_game(game.id)
        if fresh is not None and fresh.status != PLAYING:
            raise APIError(Err.GAME_NOT_PLAYING)
        raise APIError(Err.NOT_YOUR_TURN)

    db.session.flush()
    payload = serialize_game_detail(_refresh_game(game.id))
    data = {"valid": False, "error_type": mistake_type,
            "error_reason": error_reason, "game": payload}
    envelope = _envelope(data)
    _add_idempotency(user.id, request_id, "submit", game.id, envelope, now)
    db.session.commit()

    _broadcast_poem_loss(payload, {
        "player_id": user.id, "submitted_text": content,
        "error_type": mistake_type, "error_reason": error_reason,
    })
    return envelope


# ---------- 主动放弃 ----------

def resign_game(user: User, game_id: int, request_id) -> dict:
    request_id = validate_request_id(request_id)
    with game_lock(game_id):
        existing = _get_idempotency(user.id, request_id)
        if existing is not None:
            return json.loads(existing.response_json)

        game = db.session.get(Game, game_id)
        if game is None:
            raise APIError(Err.GAME_NOT_FOUND)
        _ensure_participant(game, user)
        now = utcnow()

        # 超时与放弃同时发生：now > deadline 时超时优先结算，放弃不生效
        if _is_expired(game, now):
            payload = _settle_timeout_locked(game, now)
            if payload is not None:
                db.session.commit()
                _broadcast_timeout(payload)
                raise APIError(Err.GAME_NOT_PLAYING, "回合已超时，本局已判负结束",
                               data={"game": payload})
            db.session.rollback()
            game = _refresh_game(game_id)
            if game is None:
                raise APIError(Err.GAME_NOT_FOUND)

        if game.status != PLAYING:
            # 本人此前已因放弃判负：幂等返回已结束状态
            if game.end_reason == EndReason.RESIGNED.value and game.loser_id == user.id:
                envelope = _envelope({"resigned": True, "game": serialize_game_detail(game)})
                _add_idempotency(user.id, request_id, "resign", game_id, envelope, now)
                db.session.commit()
                return envelope
            raise APIError(Err.GAME_NOT_PLAYING)

        if game.current_player_id != user.id:
            raise APIError(Err.NOT_YOUR_TURN)

        if not _apply_settlement(game, reason=EndReason.RESIGNED.value, loser_id=user.id,
                                 now=now, expect_turn=game.turn_number):
            db.session.rollback()
            raise APIError(Err.GAME_NOT_PLAYING)

        db.session.flush()
        payload = serialize_game_detail(_refresh_game(game_id))
        envelope = _envelope({"resigned": True, "game": payload})
        _add_idempotency(user.id, request_id, "resign", game_id, envelope, now)
        db.session.commit()
        _broadcast_resigned(payload)
        return envelope


# ---------- 查询 ----------

def get_game_detail(user: User, game_id: int) -> dict:
    with game_lock(game_id):
        game = db.session.get(Game, game_id)
        if game is None:
            raise APIError(Err.GAME_NOT_FOUND)
        _ensure_participant(game, user)
        now = utcnow()
        if _is_expired(game, now):
            payload = _settle_timeout_locked(game, now)
            if payload is not None:
                db.session.commit()
                _broadcast_timeout(payload)
            else:
                db.session.rollback()
                payload = serialize_game_detail(_refresh_game(game_id))
            return payload
        return serialize_game_detail(game)


def list_my_games(user: User, page: int, page_size: int):
    now = utcnow()
    # 惰性结算我参与且已到期的对局
    expired_ids = [
        gid for (gid,) in db.session.query(Game.id)
        .filter(Game.status == PLAYING, Game.turn_deadline < now,
                or_(Game.player1_id == user.id, Game.player2_id == user.id)).all()
    ]
    # 先结束读取事务，再逐个进入对局锁结算，避免持事务等待锁
    db.session.remove()
    for gid in expired_ids:
        settle_timeout_if_expired(gid, now)

    query = db.session.query(Game).filter(
        or_(Game.player1_id == user.id, Game.player2_id == user.id)
    )
    total = query.count()
    games = (
        query.order_by(Game.created_at.desc(), Game.id.desc())
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    items = []
    for game in games:
        opponent_id = game.player2_id if game.player1_id == user.id else game.player1_id
        my_result = None
        if game.status == FINISHED:
            my_result = "WIN" if game.winner_id == user.id else "LOSE"
        items.append({
            "id": game.id, "room_id": game.room_id, "room_name": game.room_name or None,
            "keyword": game.keyword, "bot_difficulty": game.bot_difficulty,
            "status": game.status,
            "opponent": _user_brief(opponent_id), "my_result": my_result,
            "winner_id": game.winner_id, "loser_id": game.loser_id, "end_reason": game.end_reason,
            "timeout_seconds": game.timeout_seconds,
            "started_at": to_iso(game.started_at), "finished_at": to_iso(game.finished_at),
            "created_at": to_iso(game.created_at),
        })
    return items, total
