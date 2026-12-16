from flask import Blueprint
from flask_jwt_extended import jwt_required

from app.services import stats_service
from app.utils.auth import get_current_user
from app.utils.clock import to_iso
from app.utils.responses import ok

users_bp = Blueprint("users", __name__, url_prefix="/api/users")


@users_bp.get("/profile")
@jwt_required()
def profile():
    user = get_current_user()
    return ok({
        "id": user.id,
        "username": user.username,
        "is_active": bool(user.is_active),
        "created_at": to_iso(user.created_at),
        "updated_at": to_iso(user.updated_at),
    })


@users_bp.get("/statistics")
@jwt_required()
def statistics():
    user = get_current_user()
    return ok(stats_service.get_statistics(user))
