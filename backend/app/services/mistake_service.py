"""错题本服务：仅限本人查询/删除；支持令字与错误类型筛选。"""
from typing import Optional

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import Mistake, Poem, PoemLine, User
from app.models.enums import MistakeErrorType
from app.utils.clock import to_iso


def _serialize_mistake(mistake: Mistake, detail: bool = False) -> dict:
    item = {
        "id": mistake.id,
        "game_id": mistake.game_id,
        "keyword": mistake.keyword,
        "original_input": mistake.original_input,
        "normalized_input": mistake.normalized_input,
        "error_type": mistake.error_type,
        "error_reason": mistake.error_reason,
        "poem_line_id": mistake.poem_line_id,
        "created_at": to_iso(mistake.created_at),
    }
    poem_info = None
    line_text = None
    if mistake.poem_line_id:
        line = db.session.get(PoemLine, mistake.poem_line_id)
        if line is not None:
            line_text = line.original_text
            poem = db.session.get(Poem, line.poem_id)
            if poem is not None:
                poem_info = {"id": poem.id, "title": poem.title,
                             "author": poem.author, "dynasty": poem.dynasty}
    item["poem"] = poem_info
    if detail:
        item["poem_line_text"] = line_text
    return item


def list_mistakes(user: User, keyword: Optional[str], error_type: Optional[str],
                  page: int, page_size: int):
    query = db.session.query(Mistake).filter(Mistake.user_id == user.id)
    if keyword:
        query = query.filter(Mistake.keyword == keyword)
    if error_type:
        valid_types = {t.value for t in MistakeErrorType}
        if error_type not in valid_types:
            raise APIError(Err.VALIDATION_ERROR, "error_type 取值不合法")
        query = query.filter(Mistake.error_type == error_type)
    total = query.count()
    items = (
        query.order_by(Mistake.created_at.desc(), Mistake.id.desc())
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    return [_serialize_mistake(m) for m in items], total


def get_mistake(user: User, mistake_id: int) -> dict:
    mistake = (
        db.session.query(Mistake)
        .filter(Mistake.id == mistake_id, Mistake.user_id == user.id).first()
    )
    if mistake is None:
        raise APIError(Err.MISTAKE_NOT_FOUND)
    return _serialize_mistake(mistake, detail=True)


def delete_mistake(user: User, mistake_id: int) -> None:
    mistake = (
        db.session.query(Mistake)
        .filter(Mistake.id == mistake_id, Mistake.user_id == user.id).first()
    )
    if mistake is None:
        raise APIError(Err.MISTAKE_NOT_FOUND)
    db.session.delete(mistake)
    db.session.commit()


def clear_mistakes(user: User) -> int:
    """清空当前用户的全部错题记录，返回删除条数（不影响其他用户）。"""
    deleted = (
        db.session.query(Mistake)
        .filter(Mistake.user_id == user.id)
        .delete(synchronize_session=False)
    )
    db.session.commit()
    return int(deleted or 0)
