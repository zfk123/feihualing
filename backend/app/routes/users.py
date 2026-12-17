from flask import Blueprint, request, send_from_directory
from flask_jwt_extended import jwt_required

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.services import stats_service, user_service
from app.utils.auth import get_current_user
from app.utils.responses import ok

users_bp = Blueprint("users", __name__, url_prefix="/api/users")


@users_bp.get("/profile")
@jwt_required()
def profile():
    user = get_current_user()
    return ok(user_service.serialize_profile(user))


@users_bp.get("/statistics")
@jwt_required()
def statistics():
    user = get_current_user()
    return ok(stats_service.get_statistics(user))


@users_bp.post("/avatar")
@jwt_required()
def upload_avatar():
    user = get_current_user()
    file = request.files.get("avatar") or request.files.get("file")
    user = user_service.save_avatar(user, file)
    return ok(user_service.serialize_profile(user))


@users_bp.delete("/avatar")
@jwt_required()
def reset_avatar():
    user = get_current_user()
    user = user_service.reset_avatar(user)
    return ok(user_service.serialize_profile(user))


@users_bp.get("/avatars/<filename>")
def avatar_file(filename):
    """公开读取自定义头像文件（文件名包含随机串，重置后旧文件即删除）。"""
    path = user_service.get_avatar_file_path(filename)
    if path is None:
        raise APIError(Err.NOT_FOUND)
    return send_from_directory(str(path.parent), path.name, max_age=31536000)
