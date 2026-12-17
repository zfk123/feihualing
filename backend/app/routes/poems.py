from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.services import poem_service
from app.utils.auth import get_current_user
from app.utils.request_utils import json_body
from app.utils.responses import ok
from app.utils.text_norm import is_hanzi
from app.utils.validators import parse_pagination

poems_bp = Blueprint("poems", __name__, url_prefix="/api/poems")


@poems_bp.get("/search")
@jwt_required()
def search():
    user = get_current_user()
    args = request.args
    page, page_size = parse_pagination(args, default_size=10, max_size=50)
    keyword = (args.get("keyword") or "").strip() or None
    if keyword is not None and (len(keyword) != 1 or not is_hanzi(keyword)):
        raise APIError(Err.VALIDATION_ERROR, "keyword 必须是单个汉字")
    items, total = poem_service.search_poems(
        q=(args.get("q") or "").strip() or None,
        title=(args.get("title") or "").strip() or None,
        author=(args.get("author") or "").strip() or None,
        dynasty=(args.get("dynasty") or "").strip() or None,
        content=(args.get("content") or "").strip() or None,
        keyword=keyword,
        page=page,
        page_size=page_size,
        current_user_id=user.id,
    )
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@poems_bp.get("/mine")
@jwt_required()
def my_poems():
    user = get_current_user()
    page, page_size = parse_pagination(request.args, default_size=10, max_size=50)
    items, total = poem_service.list_my_poems(user, page, page_size)
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@poems_bp.post("")
@jwt_required()
def create_poem():
    user = get_current_user()
    return ok(poem_service.create_poem(user, json_body()))


@poems_bp.put("/<int:poem_id>")
@jwt_required()
def update_poem(poem_id):
    user = get_current_user()
    return ok(poem_service.update_poem(user, poem_id, json_body()))


@poems_bp.delete("/<int:poem_id>")
@jwt_required()
def delete_poem(poem_id):
    user = get_current_user()
    poem_service.delete_poem(user, poem_id)
    return ok(None)


@poems_bp.get("/keywords")
@jwt_required()
def keywords():
    args = request.args
    page, page_size = parse_pagination(args, default_size=50, max_size=200)
    raw = (args.get("playable_only") or "true").strip().lower()
    playable_only = raw in ("1", "true", "yes", "on")
    items, total = poem_service.list_keywords(
        (args.get("search") or "").strip() or None, playable_only, page, page_size
    )
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@poems_bp.get("/keyword/<character>")
@jwt_required()
def keyword_lines(character):
    if len(character) != 1 or not is_hanzi(character):
        raise APIError(Err.VALIDATION_ERROR, "令字必须是单个汉字")
    page, page_size = parse_pagination(request.args, default_size=10, max_size=50)
    items, total = poem_service.lines_by_keyword(character, page, page_size)
    return ok({"character": character, "items": items, "total": total,
               "page": page, "page_size": page_size})


@poems_bp.get("/<int:poem_id>")
@jwt_required()
def poem_detail(poem_id):
    user = get_current_user()
    return ok(poem_service.get_poem_detail(poem_id, current_user=user))
