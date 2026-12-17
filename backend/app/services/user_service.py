"""用户资料与头像服务：头像上传/恢复默认/读取，以及用户公开信息序列化。"""
import re
from pathlib import Path
from typing import Optional
from uuid import uuid4

from flask import current_app

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import User
from app.utils.clock import to_iso, utcnow

_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def avatar_url_for(user) -> Optional[str]:
    filename = getattr(user, "avatar_filename", None)
    return f"/api/users/avatars/{filename}" if filename else None


def serialize_profile(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "avatar_url": avatar_url_for(user),
        "is_active": bool(user.is_active),
        "created_at": to_iso(user.created_at),
        "updated_at": to_iso(user.updated_at),
    }


def serialize_auth_user(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "avatar_url": avatar_url_for(user),
        "created_at": to_iso(user.created_at),
        "updated_at": to_iso(user.updated_at),
    }


def detect_image_extension(data: bytes) -> Optional[str]:
    """按文件头识别支持的图片格式（不依赖第三方图像库）。"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _avatar_dir() -> Path:
    directory = Path(current_app.config.get("AVATAR_UPLOAD_DIR") or "")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _max_avatar_bytes() -> int:
    return int(current_app.config.get("AVATAR_MAX_BYTES", 2 * 1024 * 1024))


def _remove_avatar_file(filename: Optional[str]) -> None:
    if not filename or not _FILENAME_RE.match(filename):
        return
    base = current_app.config.get("AVATAR_UPLOAD_DIR") or ""
    if not base:
        return
    path = Path(base) / filename
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass  # 清理旧文件失败不影响主流程


def save_avatar(user: User, file_storage) -> User:
    if file_storage is None:
        raise APIError(Err.VALIDATION_ERROR, "请选择头像图片")
    limit = _max_avatar_bytes()
    data = file_storage.read(limit + 1)
    if not data:
        raise APIError(Err.VALIDATION_ERROR, "头像文件为空")
    if len(data) > limit:
        if limit >= 1024 * 1024:
            raise APIError(Err.VALIDATION_ERROR, f"头像图片不能超过 {max(1, limit // (1024 * 1024))}MB")
        raise APIError(Err.VALIDATION_ERROR, "头像图片过大")
    ext = detect_image_extension(data)
    if ext is None:
        raise APIError(Err.VALIDATION_ERROR, "仅支持 PNG、JPG、WebP、GIF 图片")
    directory = _avatar_dir()
    filename = f"u{user.id}_{uuid4().hex}.{ext}"
    target = directory / filename
    old = user.avatar_filename
    target.write_bytes(data)
    user.avatar_filename = filename
    user.updated_at = utcnow()
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        try:
            target.unlink()
        except OSError:
            pass
        raise
    if old and old != filename:
        _remove_avatar_file(old)
    return user


def reset_avatar(user: User) -> User:
    old = user.avatar_filename
    if old:
        user.avatar_filename = None
        user.updated_at = utcnow()
        db.session.commit()
        _remove_avatar_file(old)
    return user


def get_avatar_file_path(filename: str) -> Optional[Path]:
    if not filename or not _FILENAME_RE.match(filename):
        return None
    base = current_app.config.get("AVATAR_UPLOAD_DIR") or ""
    if not base:
        return None
    path = Path(base) / filename
    return path if path.is_file() else None
