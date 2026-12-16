"""服务器时间工具：全系统唯一可信时间来源，支持测试注入假时钟。

数据库与业务逻辑统一使用 naive UTC datetime（SQLite 不保存时区），
序列化输出时附加 Z 后缀（to_iso）并提供 epoch 毫秒（to_ms）。
"""
from datetime import datetime, timezone
from typing import Callable, Optional

_now_provider: Optional[Callable[[], datetime]] = None


def utcnow() -> datetime:
    if _now_provider is not None:
        return _now_provider()
    return datetime.now(timezone.utc).replace(tzinfo=None)


def set_now_provider(provider: Optional[Callable[[], datetime]]) -> None:
    global _now_provider
    _now_provider = provider


def reset_now_provider() -> None:
    set_now_provider(None)


def to_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    ms = (dt.microsecond // 1000) * 1000
    return dt.replace(microsecond=ms).isoformat(timespec="milliseconds") + "Z"


def to_ms(dt: Optional[datetime]) -> Optional[int]:
    if dt is None:
        return None
    return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
