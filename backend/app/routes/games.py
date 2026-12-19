from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from app.services import game_service, room_service
from app.utils.auth import get_current_user
from app.utils.request_utils import json_body
from app.utils.responses import ok
from app.utils.validators import parse_pagination

games_bp = Blueprint("games", __name__, url_prefix="/api")


@games_bp.get("/games")
@jwt_required()
def list_games():
    user = get_current_user()
    page, page_size = parse_pagination(request.args, default_size=10, max_size=50)
    items, total = game_service.list_my_games(user, page, page_size)
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@games_bp.get("/games/<int:game_id>")
@jwt_required()
def game_detail(game_id):
    user = get_current_user()
    return ok(game_service.get_game_detail(user, game_id))


@games_bp.post("/games/<int:game_id>/submit")
@jwt_required()
def submit(game_id):
    user = get_current_user()
    data = json_body()
    envelope = game_service.submit_poem(user, game_id, data.get("content"), data.get("request_id"))
    return jsonify(envelope)


@games_bp.post("/games/<int:game_id>/resign")
@jwt_required()
def resign(game_id):
    user = get_current_user()
    data = json_body()
    envelope = game_service.resign_game(user, game_id, data.get("request_id"))
    return jsonify(envelope)


@games_bp.post("/games/<int:game_id>/rematch")
@jwt_required()
def rematch(game_id):
    user = get_current_user()
    return ok(room_service.rematch_room(user, game_id))
