from flask import Blueprint
from flask_jwt_extended import get_jwt, jwt_required

from app.services import auth_service
from app.utils.auth import get_current_user
from app.utils.clock import to_iso
from app.utils.request_utils import json_body
from app.utils.responses import ok

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def serialize_user(user) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "created_at": to_iso(user.created_at),
        "updated_at": to_iso(user.updated_at),
    }


@auth_bp.post("/register")
def register():
    data = json_body()
    user = auth_service.register(data.get("username"), data.get("password"), data.get("confirm_password"))
    return ok({"user": serialize_user(user)})


@auth_bp.post("/login")
def login():
    data = json_body()
    token, user = auth_service.login(data.get("username"), data.get("password"))
    return ok({"token": token, "user": {"id": user.id, "username": user.username}})


@auth_bp.post("/logout")
@jwt_required()
def logout():
    auth_service.logout(get_jwt().get("jti"))
    return ok(None)


@auth_bp.get("/me")
@jwt_required()
def me():
    user = get_current_user()
    return ok(serialize_user(user))


@auth_bp.post("/change-password")
@jwt_required()
def change_password():
    user = get_current_user()
    data = json_body()
    auth_service.change_password(
        user, data.get("old_password"), data.get("new_password"), data.get("confirm_password")
    )
    return ok(None)
