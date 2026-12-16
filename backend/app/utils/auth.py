from flask_jwt_extended import get_jwt_identity

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import User


def get_current_user() -> User:
    """由 JWT identity 解析当前用户（仅信任 Token，不接受前端传入的 user_id）。"""
    identity = get_jwt_identity()
    try:
        user_id = int(identity)
    except (TypeError, ValueError):
        raise APIError(Err.UNAUTHORIZED)
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        raise APIError(Err.UNAUTHORIZED)
    return user
