"""诗词服务：搜索、令字查询、作品详情、精确匹配（含连续句段）、用户投稿管理与规范化支撑。"""
import hashlib
import secrets
import threading
from array import array
from collections import OrderedDict
from typing import Dict, List, Optional, Set, Tuple

from flask import current_app
from sqlalchemy import func, or_, select, text, update

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import (
    GameMove,
    Keyword,
    Mistake,
    Poem,
    PoemLine,
    PoemLineKeyword,
    PoemSource,
    User,
)
from app.models.enums import QualityFlag, VerificationStatus
from app.utils.clock import to_iso, utcnow
from app.utils.locking import poem_catalog_lock
from app.utils.text_norm import is_hanzi, normalize_text, split_poem_content


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like(term: str) -> str:
    return f"%{_escape_like(term)}%"


def _fulltext_term(term: Optional[str]) -> bool:
    """MySQL ngram 全文索引只适用于含两个及以上汉字的查询（默认 ngram_token_size=2）。"""
    return bool(term) and len(term) >= 2 and all(is_hanzi(ch) for ch in term)


def _fulltext_match_clause(terms: List[str]):
    """构造 ngram 布尔短语查询；多个词以空格连接表示需同时出现（AND）。"""
    phrases = []
    for term in terms:
        escaped = term.replace("\\", "\\\\").replace('"', '\\"')
        phrases.append(f'"{escaped}"')
    return text(
        "MATCH (poems.title, poems.author, poems.content) "
        "AGAINST (:ft_query IN BOOLEAN MODE)"
    ).bindparams(ft_query=" ".join(phrases))


# 按令字/朝代预先聚合的升序作品 ID 缓存（仅 MySQL 大库检索路径使用；投稿变更时清空）
_FILTER_ID_CACHE_LIMIT = 32
_filter_id_cache: "OrderedDict[Tuple[str, object], array]" = OrderedDict()
_filter_id_cache_lock = threading.RLock()


def clear_poem_search_cache() -> None:
    with _filter_id_cache_lock:
        _filter_id_cache.clear()


def _cache_get_filter_ids(key: Tuple[str, object]) -> Optional[array]:
    with _filter_id_cache_lock:
        value = _filter_id_cache.get(key)
        if value is not None:
            _filter_id_cache.move_to_end(key)
        return value


def _cache_put_filter_ids(key: Tuple[str, object], ids: List[int]) -> array:
    value = array("I", ids)
    with _filter_id_cache_lock:
        _filter_id_cache[key] = value
        _filter_id_cache.move_to_end(key)
        while len(_filter_id_cache) > _FILTER_ID_CACHE_LIMIT:
            _filter_id_cache.popitem(last=False)
    return value


# 每个 MySQL 引擎只探测一次检索索引是否存在，便于未执行迁移的库回退旧 LIKE 路径
_mysql_index_state: Dict[str, Dict[str, bool]] = {}
_mysql_index_state_lock = threading.RLock()


def _mysql_search_indexes() -> Dict[str, bool]:
    bind = db.session.get_bind()
    key = str(bind.engine.url) if bind is not None else ""
    with _mysql_index_state_lock:
        cached = _mysql_index_state.get(key)
        if cached is not None:
            return cached
    state = {"fulltext": False, "line_index": False}
    try:
        poem_indexes = db.session.execute(text("SHOW INDEX FROM poems")).fetchall()
        state["fulltext"] = any(row[2] == "ft_poems_search" for row in poem_indexes)
        line_indexes = db.session.execute(text("SHOW INDEX FROM poem_lines")).fetchall()
        state["line_index"] = any(row[2] == "ix_poem_lines_id_poem" for row in line_indexes)
    except Exception:  # noqa: BLE001
        db.session.rollback()
    with _mysql_index_state_lock:
        _mysql_index_state[key] = state
    return state


def _keyword_poem_ids(keyword_id: int, use_line_index: bool = True) -> array:
    key = ("kw", keyword_id)
    cached = _cache_get_filter_ids(key)
    if cached is not None:
        return cached
    stmt = (
        select(PoemLine.poem_id)
        .join(PoemLineKeyword, PoemLineKeyword.poem_line_id == PoemLine.id)
        .where(PoemLineKeyword.keyword_id == keyword_id)
        .distinct()
    )
    if use_line_index:
        stmt = stmt.with_hint(PoemLine, "FORCE INDEX (ix_poem_lines_id_poem)", "mysql")
    rows = db.session.execute(stmt).all()
    # 在应用层排序比 MySQL 对去重后的 20 万+ ID 做 filesort 更快
    return _cache_put_filter_ids(key, sorted(row[0] for row in rows))


def _dynasty_poem_ids(dynasty: str) -> array:
    key = ("dynasty", dynasty)
    cached = _cache_get_filter_ids(key)
    if cached is not None:
        return cached
    rows = db.session.execute(
        select(Poem.id).where(Poem.dynasty == dynasty).order_by(Poem.id)
    ).all()
    return _cache_put_filter_ids(key, [row[0] for row in rows])


def _intersect_sorted_ids(left, right) -> List[int]:
    i = j = 0
    left_len, right_len = len(left), len(right)
    result: List[int] = []
    while i < left_len and j < right_len:
        a, b = int(left[i]), int(right[j])
        if a == b:
            result.append(a)
            i += 1
            j += 1
        elif a < b:
            i += 1
        else:
            j += 1
    return result


def _fetch_poems_ordered(ids: List[int]) -> List[Poem]:
    if not ids:
        return []
    rows = db.session.query(Poem).filter(Poem.id.in_(ids)).all()
    by_id = {poem.id: poem for poem in rows}
    return [by_id[poem_id] for poem_id in ids if poem_id in by_id]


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
    # 总数直接走 poem_line_keywords 覆盖索引计数，避免与 poem_lines/poems 大表连接
    total = (
        db.session.query(func.count(PoemLineKeyword.id))
        .filter(PoemLineKeyword.keyword_id == kw.id)
        .scalar()
        or 0
    )
    # 先按覆盖索引取当前页诗句 ID（按 poem_line_id 有序，与诗句 ID 一致），再回表取详情
    page_line_ids = [
        row[0]
        for row in db.session.execute(
            select(PoemLineKeyword.poem_line_id)
            .where(PoemLineKeyword.keyword_id == kw.id)
            .order_by(PoemLineKeyword.poem_line_id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    ]
    rows = []
    if page_line_ids:
        rows = (
            db.session.query(
                PoemLine, Poem.id, Poem.title, Poem.author, Poem.dynasty
            )
            .join(Poem, Poem.id == PoemLine.poem_id)
            .filter(PoemLine.id.in_(page_line_ids))
            .order_by(PoemLine.id)
            .all()
        )
    items = [
        {
            "poem_line_id": line.id,
            "line_index": line.line_index,
            "original_text": line.original_text,
            "match_text": line.match_text,
            "poem": {"id": poem_id, "title": title, "author": author, "dynasty": dynasty},
        }
        for line, poem_id, title, author, dynasty in rows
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


def _owner_map(poems: List[Poem]) -> Dict[int, dict]:
    owner_ids = {p.created_by_id for p in poems if p.created_by_id}
    if not owner_ids:
        return {}
    return {
        u.id: {"id": u.id, "username": u.username}
        for u in db.session.query(User).filter(User.id.in_(owner_ids)).all()
    }


def _serialize_poem_brief(poem: Poem, line_count: int, verification_status: str,
                          owners: Dict[int, dict], viewer_id: Optional[int] = None,
                          include_created_at: bool = False) -> dict:
    item = {
        "id": poem.id, "title": poem.title, "author": poem.author, "dynasty": poem.dynasty,
        "genre": poem.genre, "content": poem.content,
        "line_count": int(line_count),
        "verification_status": verification_status,
        "created_by": owners.get(poem.created_by_id) if poem.created_by_id else None,
        "can_manage": bool(viewer_id is not None and poem.created_by_id == viewer_id),
    }
    if include_created_at:
        item["created_at"] = to_iso(poem.created_at)
        item["source"] = poem.source
    return item


def _serialize_search_results(poems: List[Poem], total: int,
                              current_user_id: Optional[int] = None):
    ids = [p.id for p in poems]
    line_counts = {}
    if ids:
        line_counts = dict(
            db.session.query(PoemLine.poem_id, func.count(PoemLine.id))
            .filter(PoemLine.poem_id.in_(ids)).group_by(PoemLine.poem_id).all()
        )
    status_map = _verification_status_map(ids)
    owners = _owner_map(poems)
    items = [
        _serialize_poem_brief(
            p, line_counts.get(p.id, 0), status_map.get(p.id, "UNVERIFIED"),
            owners, viewer_id=current_user_id,
        )
        for p in poems
    ]
    return items, total


def _apply_text_filters(query, q, title, author, dynasty, content_term,
                        use_fulltext: bool):
    """为查询追加文本/朝代过滤条件；MySQL 下同时追加 ngram 全文预过滤。"""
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
    if content_term:
        query = query.filter(Poem.content.like(_like(content_term), escape="\\"))
    fulltext_terms = []
    if use_fulltext:
        fulltext_terms = [
            term for term in (q, title, author, content_term)
            if _fulltext_term(term)
        ]
        if fulltext_terms:
            # 先用 ngram 全文索引缩小候选集，再执行上面的 LIKE 条件做精确校验
            query = query.filter(_fulltext_match_clause(fulltext_terms))
    return query, fulltext_terms


def _paginate_poem_ids(matched_ids, page: int, page_size: int,
                       current_user_id: Optional[int] = None):
    total = len(matched_ids)
    offset = (page - 1) * page_size
    page_ids = [int(pid) for pid in matched_ids[offset:offset + page_size]]
    poems = _fetch_poems_ordered(page_ids)
    return _serialize_search_results(poems, total, current_user_id)


def search_poems(q=None, title=None, author=None, dynasty=None, content=None, keyword=None,
                 page: int = 1, page_size: int = 10, current_user_id: Optional[int] = None):
    bind = db.session.get_bind()
    dialect = bind.dialect.name if bind is not None else ""
    use_mysql = dialect in ("mysql", "mariadb")
    index_state = _mysql_search_indexes() if use_mysql else {}
    use_fulltext = bool(index_state.get("fulltext"))
    use_line_index = bool(index_state.get("line_index"))

    # 单字诗句内容检索等价于按令字检索，走令字索引避免 MEDIUMTEXT 全表 LIKE
    keyword_char = keyword
    content_term = content
    if (use_mysql and not keyword_char and content_term
            and len(content_term) == 1 and is_hanzi(content_term)):
        keyword_char = content_term
        content_term = None

    keyword_id = None
    if keyword_char:
        keyword_id = (
            db.session.query(Keyword.id).filter(Keyword.character == keyword_char).scalar()
        )
        if keyword_id is None:
            return [], 0

    text_filters = any((q, title, author, content_term))
    if use_mysql and keyword_id is not None:
        if not text_filters:
            # 仅按令字（可叠加朝代）：用缓存的作品 ID 升序列表做分页/交集
            keyword_ids = _keyword_poem_ids(keyword_id, use_line_index)
            matched_ids = (
                _intersect_sorted_ids(keyword_ids, _dynasty_poem_ids(dynasty))
                if dynasty else keyword_ids
            )
            return _paginate_poem_ids(matched_ids, page, page_size, current_user_id)
        fulltext_terms = [
            term for term in (q, title, author, content_term)
            if use_fulltext and _fulltext_term(term)
        ]
        if fulltext_terms:
            # 令字 + 文本条件：先用全文索引取出候选作品 ID，再与令字作品 ID 求交集
            # （不含令字 IN 子查询，避免千万级连接）
            keyword_ids = _keyword_poem_ids(keyword_id, use_line_index)
            candidate_query = db.session.query(Poem.id)
            candidate_query, _ = _apply_text_filters(
                candidate_query, q, title, author, dynasty, content_term, use_fulltext
            )
            candidate_ids = [row[0] for row in candidate_query.order_by(Poem.id).all()]
            matched_ids = _intersect_sorted_ids(candidate_ids, keyword_ids)
            return _paginate_poem_ids(matched_ids, page, page_size, current_user_id)

    query = db.session.query(Poem)
    query, _ = _apply_text_filters(
        query, q, title, author, dynasty, content_term, use_fulltext
    )
    if keyword_id is not None:
        subq = (
            select(PoemLine.poem_id)
            .join(PoemLineKeyword, PoemLineKeyword.poem_line_id == PoemLine.id)
            .where(PoemLineKeyword.keyword_id == keyword_id)
        )
        if use_line_index:
            # 强制走覆盖索引 (id, poem_id)，避免回表读取 poem_lines 聚簇索引
            subq = subq.with_hint(PoemLine, "FORCE INDEX (ix_poem_lines_id_poem)", "mysql")
        query = query.filter(Poem.id.in_(subq))

    total = query.with_entities(func.count(Poem.id)).scalar() or 0
    poems = query.order_by(Poem.id).offset((page - 1) * page_size).limit(page_size).all()
    return _serialize_search_results(poems, total, current_user_id)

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


def get_poem_detail(poem_id: int, current_user: Optional[User] = None) -> dict:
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
    owners = _owner_map([poem])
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
        "created_by": owners.get(poem.created_by_id) if poem.created_by_id else None,
        "can_manage": bool(current_user is not None and poem.created_by_id == current_user.id),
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


# ---------- 用户投稿与管理 ----------

_MAX_TITLE_LEN = 255
_MAX_AUTHOR_LEN = 120
_MAX_DYNASTY_LEN = 30
_MAX_GENRE_LEN = 30
_MAX_SOURCE_LEN = 255
_MAX_CONTENT_LEN = 5000
_MAX_LINE_HANZI = 80
_MAX_LINES = 500
_DEFAULT_AUTHOR = "佚名"
_DEFAULT_SOURCE = "用户投稿"


def _clean_single_line(value, label: str, *, max_len: int, required: bool = True,
                       default: str = "") -> str:
    if value is None:
        if required:
            raise APIError(Err.VALIDATION_ERROR, f"请输入{label}")
        return default
    if not isinstance(value, str):
        raise APIError(Err.VALIDATION_ERROR, f"{label}格式不正确")
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if "\n" in text:
        raise APIError(Err.VALIDATION_ERROR, f"{label}不能包含换行")
    text = " ".join(text.split())
    if not text:
        if required:
            raise APIError(Err.VALIDATION_ERROR, f"请输入{label}")
        return default
    if len(text) > max_len:
        raise APIError(Err.VALIDATION_ERROR, f"{label}长度不能超过 {max_len} 个字符")
    return text


def _validate_poem_data(data: dict) -> Tuple[dict, List[Dict[str, str]]]:
    if not isinstance(data, dict):
        raise APIError(Err.VALIDATION_ERROR, "请求数据格式不正确")
    title = _clean_single_line(data.get("title"), "诗词标题", max_len=_MAX_TITLE_LEN)
    author = _clean_single_line(
        data.get("author"), "作者", max_len=_MAX_AUTHOR_LEN, required=False, default=_DEFAULT_AUTHOR)
    dynasty = _clean_single_line(data.get("dynasty"), "朝代", max_len=_MAX_DYNASTY_LEN)
    genre = _clean_single_line(data.get("genre"), "文体", max_len=_MAX_GENRE_LEN)
    source = _clean_single_line(
        data.get("source"), "来源", max_len=_MAX_SOURCE_LEN, required=False, default=_DEFAULT_SOURCE)
    raw_content = data.get("content")
    if not isinstance(raw_content, str) or not raw_content.strip():
        raise APIError(Err.VALIDATION_ERROR, "请输入诗词正文")
    content = raw_content.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(content) > _MAX_CONTENT_LEN:
        raise APIError(Err.VALIDATION_ERROR, f"诗词正文长度不能超过 {_MAX_CONTENT_LEN} 个字符")
    segments = split_poem_content(content)
    if not segments:
        raise APIError(Err.VALIDATION_ERROR, "正文中未找到有效诗句，请包含汉字并以标点断句")
    if len(segments) > _MAX_LINES:
        raise APIError(Err.VALIDATION_ERROR, f"正文最多包含 {_MAX_LINES} 句")
    for seg in segments:
        if len(seg["match_text"]) > _MAX_LINE_HANZI:
            preview = seg["match_text"][:10]
            raise APIError(
                Err.VALIDATION_ERROR,
                f"单句「{preview}…」超过 {_MAX_LINE_HANZI} 个汉字，请用标点断句后再提交",
            )
    fields = {
        "title": title, "author": author, "dynasty": dynasty, "genre": genre,
        "source": source, "content": content,
    }
    return fields, segments


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _ensure_poem_unique(title: str, author: str, content_hash: str,
                        exclude_id: Optional[int] = None) -> None:
    query = db.session.query(Poem.id).filter_by(
        title=title, author=author, content_hash=content_hash)
    if exclude_id is not None:
        query = query.filter(Poem.id != exclude_id)
    if query.first() is not None:
        raise APIError(Err.POEM_DUPLICATE)


def _playable_min_lines() -> int:
    return int(current_app.config.get("KEYWORD_PLAYABLE_MIN_LINES", 20))


def _ensure_keywords(chars) -> Dict[str, Keyword]:
    chars = list(chars)
    if not chars:
        return {}
    existing = {
        kw.character: kw
        for kw in db.session.query(Keyword).filter(Keyword.character.in_(chars)).all()
    }
    for ch in chars:
        if ch not in existing:
            kw = Keyword(character=ch, line_count=0, is_playable=False)
            db.session.add(kw)
            existing[ch] = kw
    db.session.flush()
    return existing


def _add_poem_lines(poem_id: int, segments: List[Dict[str, str]]) -> None:
    """写入诗句、建立令字索引并更新关键词出现次数与可玩标识。"""
    char_counts: Dict[str, int] = {}
    lines: List[PoemLine] = []
    for idx, seg in enumerate(segments):
        line = PoemLine(
            poem_id=poem_id, line_index=idx,
            original_text=seg["original_text"],
            normalized_text=seg["normalized_text"],
            match_text=seg["match_text"],
        )
        db.session.add(line)
        lines.append(line)
        for ch in set(seg["match_text"]):
            char_counts[ch] = char_counts.get(ch, 0) + 1
    db.session.flush()

    keywords = _ensure_keywords(char_counts.keys())
    threshold = _playable_min_lines()
    for line in lines:
        for ch in set(line.match_text):
            db.session.add(PoemLineKeyword(poem_line_id=line.id, keyword_id=keywords[ch].id))
    for ch, cnt in char_counts.items():
        kw = keywords[ch]
        kw.line_count = (kw.line_count or 0) + cnt
        kw.is_playable = kw.line_count >= threshold


def _detach_line_references(line_ids: List[int]) -> None:
    """删除/重建诗句前解除历史对局行动与错题本对诗句行的引用（外键可空）。"""
    if not line_ids:
        return
    db.session.execute(
        update(GameMove).where(GameMove.poem_line_id.in_(line_ids)).values(poem_line_id=None))
    db.session.execute(
        update(GameMove).where(GameMove.end_line_id.in_(line_ids)).values(end_line_id=None))
    db.session.execute(
        update(Mistake).where(Mistake.poem_line_id.in_(line_ids)).values(poem_line_id=None))


def _remove_poem_lines(poem_id: int) -> None:
    """移除作品的全部诗句与索引，并回退关键词出现次数/可玩标识。"""
    lines = db.session.query(PoemLine).filter_by(poem_id=poem_id).all()
    if not lines:
        return
    line_ids = [line.id for line in lines]
    char_counts: Dict[str, int] = {}
    for line in lines:
        for ch in set(line.match_text):
            char_counts[ch] = char_counts.get(ch, 0) + 1

    _detach_line_references(line_ids)
    db.session.query(PoemLineKeyword).filter(
        PoemLineKeyword.poem_line_id.in_(line_ids)
    ).delete(synchronize_session=False)
    db.session.query(PoemLine).filter(PoemLine.id.in_(line_ids)).delete(synchronize_session=False)
    for line in lines:
        db.session.expunge(line)
    db.session.flush()

    if char_counts:
        keywords = {
            kw.character: kw
            for kw in db.session.query(Keyword).filter(
                Keyword.character.in_(list(char_counts))).all()
        }
        threshold = _playable_min_lines()
        for ch, cnt in char_counts.items():
            kw = keywords.get(ch)
            if kw is None:
                continue
            kw.line_count = max(0, (kw.line_count or 0) - cnt)
            kw.is_playable = kw.line_count >= threshold
    db.session.flush()


def _get_owned_poem(user: User, poem_id: int) -> Poem:
    poem = db.session.get(Poem, poem_id)
    if poem is None:
        raise APIError(Err.POEM_NOT_FOUND)
    if poem.created_by_id is None or poem.created_by_id != user.id:
        raise APIError(Err.POEM_NOT_OWNED)
    return poem


def create_poem(user: User, data: dict) -> dict:
    with poem_catalog_lock():
        fields, segments = _validate_poem_data(data)
        content = fields["content"]
        content_hash = _content_hash(content)
        _ensure_poem_unique(fields["title"], fields["author"], content_hash)
        now = utcnow()
        poem = Poem(
            title=fields["title"], author=fields["author"], dynasty=fields["dynasty"],
            genre=fields["genre"], content=content,
            normalized_content=normalize_text(content, keep_newlines=True),
            source=fields["source"], content_hash=content_hash,
            quality_flag=QualityFlag.OK.value, quality_note=None,
            created_by_id=user.id, created_at=now,
        )
        db.session.add(poem)
        db.session.flush()
        note = f"由用户「{user.username}」添加"
        if fields["source"] != _DEFAULT_SOURCE:
            note += f"；自述来源：{fields['source']}"
        db.session.add(PoemSource(
            poem_id=poem.id, source_name="用户投稿", source_url="",
            source_type="user_submitted", license=None, base_edition=None,
            verification_status=VerificationStatus.UNVERIFIED.value,
            verification_note=note, fetched_at=now,
        ))
        _add_poem_lines(poem.id, segments)
        db.session.commit()
        clear_poem_search_cache()
        return get_poem_detail(poem.id, current_user=user)


def update_poem(user: User, poem_id: int, data: dict) -> dict:
    with poem_catalog_lock():
        poem = _get_owned_poem(user, poem_id)
        merged = {
            "title": data.get("title") if data.get("title") is not None else poem.title,
            "author": data.get("author") if data.get("author") is not None else poem.author,
            "dynasty": data.get("dynasty") if data.get("dynasty") is not None else poem.dynasty,
            "genre": data.get("genre") if data.get("genre") is not None else poem.genre,
            "source": data.get("source") if data.get("source") is not None else poem.source,
            "content": data.get("content") if data.get("content") is not None else poem.content,
        }
        fields, segments = _validate_poem_data(merged)
        content_hash = _content_hash(fields["content"])
        _ensure_poem_unique(fields["title"], fields["author"], content_hash, exclude_id=poem.id)
        content_changed = fields["content"] != poem.content
        poem.title = fields["title"]
        poem.author = fields["author"]
        poem.dynasty = fields["dynasty"]
        poem.genre = fields["genre"]
        poem.source = fields["source"]
        poem.content = fields["content"]
        poem.normalized_content = normalize_text(fields["content"], keep_newlines=True)
        poem.content_hash = content_hash
        if content_changed:
            _remove_poem_lines(poem.id)
            _add_poem_lines(poem.id, segments)
            db.session.expire(poem, ["lines"])
        db.session.commit()
        clear_poem_search_cache()
        return get_poem_detail(poem.id, current_user=user)


def delete_poem(user: User, poem_id: int) -> None:
    with poem_catalog_lock():
        poem = _get_owned_poem(user, poem_id)
        _remove_poem_lines(poem.id)
        db.session.query(PoemSource).filter_by(poem_id=poem.id).delete(synchronize_session=False)
        db.session.expire(poem, ["lines", "sources"])
        db.session.delete(poem)
        db.session.commit()
        clear_poem_search_cache()


def list_my_poems(user: User, page: int = 1, page_size: int = 10):
    query = db.session.query(Poem).filter(Poem.created_by_id == user.id)
    total = query.count()
    poems = (
        query.order_by(Poem.created_at.desc(), Poem.id.desc())
        .offset((page - 1) * page_size).limit(page_size).all()
    )
    ids = [p.id for p in poems]
    line_counts = {}
    if ids:
        line_counts = dict(
            db.session.query(PoemLine.poem_id, func.count(PoemLine.id))
            .filter(PoemLine.poem_id.in_(ids)).group_by(PoemLine.poem_id).all()
        )
    status_map = _verification_status_map(ids)
    owners = _owner_map(poems)
    items = [
        _serialize_poem_brief(
            p, line_counts.get(p.id, 0), status_map.get(p.id, "UNVERIFIED"),
            owners, viewer_id=user.id, include_created_at=True,
        )
        for p in poems
    ]
    return items, total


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
