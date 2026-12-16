from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.services import room_service
from app.utils.auth import get_current_user
from app.utils.request_utils import json_body
from app.utils.responses import ok
from app.utils.validators import parse_pagination

rooms_bp = Blueprint("rooms", __name__, url_prefix="/api")


@rooms_bp.post("/rooms")
@jwt_required()
def create_room():
    user = get_current_user()
    room = room_service.create_room(user, json_body())
    return ok(room_service.serialize_room(room))


@rooms_bp.get("/rooms")
@jwt_required()
def list_rooms():
    user = get_current_user()
    page, page_size = parse_pagination(request.args, default_size=10, max_size=50)
    status_filter = (request.args.get("status") or "").strip() or None
    items, total = room_service.list_rooms(user, status_filter, page, page_size)
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@rooms_bp.get("/rooms/<int:room_id>")
@jwt_required()
def room_detail(room_id):
    room = room_service.get_room(room_id)
    return ok(room_service.serialize_room(room))


@rooms_bp.post("/rooms/<int:room_id>/join")
@jwt_required()
def join_room(room_id):
    user = get_current_user()
    room = room_service.join_room(user, room_id)
    return ok(room_service.serialize_room(room))


@rooms_bp.post("/rooms/<int:room_id>/leave")
@jwt_required()
def leave_room(room_id):
    user = get_current_user()
    room_service.leave_room(user, room_id)
    return ok(None)


@rooms_bp.post("/rooms/<int:room_id>/update")
@jwt_required()
def update_room(room_id):
    user = get_current_user()
    room = room_service.update_room(user, room_id, json_body())
    return ok(room_service.serialize_room(room))


@rooms_bp.post("/rooms/<int:room_id>/start")
@jwt_required()
def start_room(room_id):
    user = get_current_user()
    return ok(room_service.start_game(user, room_id))


@rooms_bp.post("/rooms/<int:room_id>/add-bot")
@jwt_required()
def add_bot(room_id):
    user = get_current_user()
    from app.services import bot_service
    room = bot_service.add_bot_to_room(user, room_id)
    return ok(room_service.serialize_room(room))
