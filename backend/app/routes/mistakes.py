from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.services import mistake_service
from app.utils.auth import get_current_user
from app.utils.responses import ok
from app.utils.text_norm import is_hanzi
from app.utils.validators import parse_pagination

mistakes_bp = Blueprint("mistakes", __name__, url_prefix="/api")


@mistakes_bp.get("/mistakes")
@jwt_required()
def list_mistakes():
    user = get_current_user()
    page, page_size = parse_pagination(request.args, default_size=10, max_size=50)
    keyword = (request.args.get("keyword") or "").strip() or None
    if keyword is not None and (len(keyword) != 1 or not is_hanzi(keyword)):
        raise APIError(Err.VALIDATION_ERROR, "keyword 必须是单个汉字")
    error_type = (request.args.get("error_type") or "").strip() or None
    items, total = mistake_service.list_mistakes(user, keyword, error_type, page, page_size)
    return ok({"items": items, "total": total, "page": page, "page_size": page_size})


@mistakes_bp.get("/mistakes/<int:mistake_id>")
@jwt_required()
def mistake_detail(mistake_id):
    user = get_current_user()
    return ok(mistake_service.get_mistake(user, mistake_id))


@mistakes_bp.delete("/mistakes")
@jwt_required()
def clear_mistakes():
    user = get_current_user()
    deleted = mistake_service.clear_mistakes(user)
    return ok({"deleted": deleted})


@mistakes_bp.delete("/mistakes/<int:mistake_id>")
@jwt_required()
def delete_mistake(mistake_id):
    user = get_current_user()
    mistake_service.delete_mistake(user, mistake_id)
    return ok(None)
