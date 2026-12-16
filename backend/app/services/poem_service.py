"""诗词服务：搜索、令字查询、作品详情、精确匹配（含连续句段）与规范化支撑。"""
import secrets
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import func, or_, select

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import Keyword, Poem, PoemLine, PoemLineKeyword, PoemSource
from app.utils.clock import to_iso
from app.utils.text_norm import is_hanzi


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like(term: str) -> str:
    return f"%{_escape_like(term)}%"


# ---------- 令字 ----------

def get_keyword(character: str) -> Optional[Keyword]:
    return db.session.query(Keyword).filter_by(character=character).first()


def is_playable_keyword(character: str) -> bool:
    kw = get_keyword(character)
    return bool(kw and kw.is_playable)


def get_random_playable_keyword() -> str:
    chars = [c for (c,) in db.session.query(Keyword.character).filter(Keyword.is_playable.is_(True)).all()]
    if not chars:
        raise APIError(Err.CONFLICT, "令字库为空，请先导入诗词数据")
    return secrets.choice(chars)


def list_keywords(search: Optional[str], playable_only: bool, page: int, page_size: int):
    query = db.session.query(Keyword)
    if playable_only:
        query = query.filter(Keyword.is_playable.is_(True))
    if search:
        chars = [c for c in search if is_hanzi(c)]
        if not chars:
            return [], 0
        query = query.filter(Keyword.character.in_(chars))
    total = query.count()
    items = (
        query.order_by(Keyword.line_count.desc(), Keyword.character)
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    return [
        {"character": kw.character, "line_count": kw.line_count, "is_playable": bool(kw.is_playable)}
        for kw in items
    ], total


def lines_by_keyword(character: str, page: int, page_size: int):
    kw = get_keyword(character)
    if kw is None:
        raise APIError(Err.KEYWORD_NOT_FOUND)
    query = (
        db.session.query(PoemLine, Poem)
        .join(Poem, Poem.id == PoemLine.poem_id)
        .join(PoemLineKeyword, PoemLineKeyword.poem_line_id == PoemLine.id)
        .filter(PoemLineKeyword.keyword_id == kw.id)
    )
    total = query.count()
    rows = query.order_by(PoemLine.id).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "poem_line_id": line.id,
            "line_index": line.line_index,
            "original_text": line.original_text,
            "match_text": line.match_text,
            "poem": {"id": poem.id, "title": poem.title, "author": poem.author, "dynasty": poem.dynasty},
        }
        for line, poem in rows
    ]
    return items, total


# ---------- 作品查询 ----------

def _verification_status_map(poem_ids: List[int]) -> Dict[int, str]:
    """聚合每部作品的核验状态：任一 VERIFIED→VERIFIED；否则任一 DISPUTED→DISPUTED；
    否则任一 UNVERIFIED→UNVERIFIED；全部 REJECTED→REJECTED。"""
    if not poem_ids:
        return {}
    rows = (
        db.session.query(PoemSource.poem_id, PoemSource.verification_status)
        .filter(PoemSource.poem_id.in_(poem_ids)).all()
    )
    statuses: Dict[int, Set[str]] = {}
    for pid, status in rows:
        statuses.setdefault(pid, set()).add(status)
    result: Dict[int, str] = {}
    for pid, values in statuses.items():
        if "VERIFIED" in values:
            result[pid] = "VERIFIED"
        elif "DISPUTED" in values:
            result[pid] = "DISPUTED"
        elif "UNVERIFIED" in values:
            result[pid] = "UNVERIFIED"
        else:
            result[pid] = "REJECTED"
    return result


def search_poems(q=None, title=None, author=None, dynasty=None, content=None, keyword=None,
                 page: int = 1, page_size: int = 10):
    query = db.session.query(Poem)
    if q:
        like = _like(q)
        query = query.filter(or_(
            Poem.title.like(like, escape="\\"),
            Poem.author.like(like, escape="\\"),
            Poem.content.like(like, escape="\\"),
        ))
    if title:
        query = query.filter(Poem.title.like(_like(title), escape="\\"))
    if author:
        query = query.filter(Poem.author.like(_like(author), escape="\\"))
    if dynasty:
        query = query.filter(Poem.dynasty == dynasty)
    if content:
        query = query.filter(Poem.content.like(_like(content), escape="\\"))
    if keyword:
        subq = (
            select(PoemLine.poem_id)
            .join(PoemLineKeyword, PoemLineKeyword.poem_line_id == PoemLine.id)
            .join(Keyword, Keyword.id == PoemLineKeyword.keyword_id)
            .where(Keyword.character == keyword)
        )
        query = query.filter(Poem.id.in_(subq))

    total = query.count()
    poems = query.order_by(Poem.id).offset((page - 1) * page_size).limit(page_size).all()
    ids = [p.id for p in poems]
    line_counts = {}
    if ids:
        line_counts = dict(
            db.session.query(PoemLine.poem_id, func.count(PoemLine.id))
            .filter(PoemLine.poem_id.in_(ids)).group_by(PoemLine.poem_id).all()
        )
    status_map = _verification_status_map(ids)
    items = [
        {
            "id": p.id, "title": p.title, "author": p.author, "dynasty": p.dynasty,
            "genre": p.genre, "content": p.content,
            "line_count": int(line_counts.get(p.id, 0)),
            "verification_status": status_map.get(p.id, "UNVERIFIED"),
        }
        for p in poems
    ]
    return items, total


def serialize_source(source: PoemSource) -> dict:
    return {
        "source_name": source.source_name,
        "source_url": source.source_url,
        "source_type": source.source_type,
        "source_version": source.source_version,
        "source_revision": source.source_revision,
        "license": source.license,
        "base_edition": source.base_edition,
        "verification_status": source.verification_status,
        "verification_note": source.verification_note,
        "fetched_at": to_iso(source.fetched_at),
        "verified_at": to_iso(source.verified_at),
    }


def get_poem_detail(poem_id: int) -> dict:
    poem = db.session.get(Poem, poem_id)
    if poem is None:
        raise APIError(Err.POEM_NOT_FOUND)
    lines = (
        db.session.query(PoemLine).filter_by(poem_id=poem_id)
        .order_by(PoemLine.line_index).all()
    )
    sources = (
        db.session.query(PoemSource).filter_by(poem_id=poem_id)
        .order_by(PoemSource.id).all()
    )
    detail = {
        "id": poem.id,
        "title": poem.title,
        "author": poem.author,
        "dynasty": poem.dynasty,
        "genre": poem.genre,
        "content": poem.content,
        "normalized_content": poem.normalized_content,
        "source": poem.source,
        "quality_flag": poem.quality_flag,
        "quality_note": poem.quality_note,
        "created_at": to_iso(poem.created_at),
        "lines": [
            {
                "id": line.id, "line_index": line.line_index,
                "original_text": line.original_text,
                "normalized_text": line.normalized_text,
                "match_text": line.match_text,
            }
            for line in lines
        ],
        "sources": [serialize_source(s) for s in sources],
        "verification_status": _verification_status_map([poem.id]).get(poem.id, "UNVERIFIED"),
    }
    return detail


# ---------- 精确匹配 ----------

def find_line_match(match_text: str) -> Optional[dict]:
    """在诗词库中精确查找提交的汉字串对应的连续句段。

    算法：枚举输入的前缀，在 poem_lines.match_text 索引上查候选起始句；
    在同一作品内向后连续拼接诗句，若恰好等于输入则命中（1..N 句）。
    多解取：句数最少 → poem_id 最小 → line_index 最小。
    返回 {poem_line_id, end_line_id, line_count, span_line_ids, matched_text, poem_id} 或 None。
    """
    n = len(match_text)
    if n == 0:
        return None
    prefixes = [match_text[:k] for k in range(1, n + 1)]
    rows = (
        db.session.query(PoemLine.id, PoemLine.poem_id, PoemLine.line_index, PoemLine.match_text)
        .filter(PoemLine.match_text.in_(prefixes)).all()
    )
    if not rows:
        return None

    best = None  # (key, candidate)
    for line_id, poem_id, line_index, start_match in rows:
        offset = len(start_match)
        span_ids = [line_id]
        ok = offset == n
        if not ok:
            following = (
                db.session.query(PoemLine.id, PoemLine.match_text)
                .filter(PoemLine.poem_id == poem_id, PoemLine.line_index > line_index)
                .order_by(PoemLine.line_index).all()
            )
            for next_id, next_match in following:
                end = offset + len(next_match)
                if end > n:
                    break
                if match_text[offset:end] != next_match:
                    break
                span_ids.append(next_id)
                offset = end
                if offset == n:
                    ok = True
                    break
        if not ok:
            continue
        span_count = len(span_ids)
        candidate = {
            "poem_line_id": span_ids[0],
            "end_line_id": span_ids[-1],
            "line_count": span_count,
            "span_line_ids": span_ids,
            "matched_text": match_text,
            "poem_id": poem_id,
        }
        key = (span_count, poem_id, line_index)
        if best is None or key < best[0]:
            best = (key, candidate)
    return best[1] if best else None


def build_move_display(match: dict) -> Tuple[dict, dict, str]:
    """返回 (poem_brief, span_info, display_text)。"""
    line_ids = match["span_line_ids"]
    lines = {
        line.id: line
        for line in db.session.query(PoemLine).filter(PoemLine.id.in_(line_ids)).all()
    }
    display_text = "".join(lines[i].original_text for i in line_ids if i in lines)
    start_line = lines.get(line_ids[0])
    poem = db.session.get(Poem, start_line.poem_id) if start_line else None
    poem_brief = (
        {"id": poem.id, "title": poem.title, "author": poem.author, "dynasty": poem.dynasty}
        if poem else None
    )
    return poem_brief, {"poem_line_id": match["poem_line_id"], "line_count": match["line_count"]}, display_text
