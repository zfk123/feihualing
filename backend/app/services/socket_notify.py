"""Socket.IO 广播与在线连接登记（单进程内存结构，见 ARCHITECTURE.md §9）。"""
import logging
from typing import Dict, Iterable, List, Optional, Set

from app.extensions import socketio
from app.utils.clock import to_ms, utcnow

logger = logging.getLogger(__name__)

# user_id -> {sid}；sid -> user_id
_user_sids: Dict[int, Set[str]] = {}
_sid_users: Dict[str, int] = {}


def room_channel(room_id: int) -> str:
    return f"room:{room_id}"


def game_channel(game_id: int) -> str:
    return f"game:{game_id}"


def register_sid(user_id: int, sid: str) -> None:
    _user_sids.setdefault(user_id, set()).add(sid)
    _sid_users[sid] = user_id


def unregister_sid(sid: str) -> Optional[int]:
    user_id = _sid_users.pop(sid, None)
    if user_id is not None:
        sids = _user_sids.get(user_id)
        if sids is not None:
            sids.discard(sid)
            if not sids:
                _user_sids.pop(user_id, None)
    return user_id


def user_for_sid(sid: str) -> Optional[int]:
    return _sid_users.get(sid)


def sids_for_user(user_id: int) -> List[str]:
    return list(_user_sids.get(user_id, set()))


def join_user_sids_to_channel(user_ids: Iterable[int], channel: str) -> None:
    """把指定用户的全部在线连接加入某个频道（服务器侧操作）。"""
    for uid in set(user_ids):
        for sid in list(_user_sids.get(uid, set())):
            try:
                socketio.server.enter_room(sid, channel)
            except Exception:  # pragma: no cover
                logger.exception("加入频道失败 sid=%s channel=%s", sid, channel)


def _stamp(payload: dict) -> dict:
    data = dict(payload)
    data.setdefault("server_time_ms", to_ms(utcnow()))
    return data


def emit_room_event(room_id: int, event: str, payload: dict) -> None:
    socketio.emit(event, _stamp(payload), room=room_channel(room_id))


def emit_game_event(game_id: int, event: str, payload: dict) -> None:
    socketio.emit(event, _stamp(payload), room=game_channel(game_id))
