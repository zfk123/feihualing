import hashlib

import pytest

from app.extensions import db
from app.models import Poem, PoemLine
from app.services import poem_service
from app.utils.clock import utcnow
from app.utils.text_norm import normalize_input
from tests.helpers import auth, create_user, seed_poems


@pytest.fixture()
def seeded(app, client):
    poems = seed_poems(app)
    _uid, token = create_user(client, "alice")
    return {"poems": poems, "token": token}


def test_poems_require_auth(client, seeded):
    for url in ["/api/poems/search", "/api/poems/keywords", "/api/poems/keyword/月", "/api/poems/1"]:
        resp = client.get(url)
        assert resp.status_code == 401
        assert resp.get_json()["code"] == 1001


def test_search_by_title(client, seeded):
    resp = client.get("/api/poems/search?title=水调歌头", headers=auth(seeded["token"]))
    body = resp.get_json()
    assert body["code"] == 0
    assert body["data"]["total"] == 1
    item = body["data"]["items"][0]
    assert item["author"] == "苏轼"
    assert item["dynasty"] == "宋"
    assert item["line_count"] == 4
    assert item["verification_status"] == "UNVERIFIED"


def test_search_by_author_and_dynasty(client, seeded):
    token = seeded["token"]
    body = client.get("/api/poems/search?author=李白", headers=auth(token)).get_json()
    assert body["data"]["total"] == 2
    body = client.get("/api/poems/search?dynasty=宋", headers=auth(token)).get_json()
    assert body["data"]["total"] == 1
    body = client.get("/api/poems/search?author=李白&dynasty=唐", headers=auth(token)).get_json()
    assert body["data"]["total"] == 2


def test_search_by_content_and_q(client, seeded):
    token = seeded["token"]
    body = client.get("/api/poems/search?content=明月", headers=auth(token)).get_json()
    assert body["data"]["total"] == 4  # 水调歌头/静夜思/山居秋暝/月下独酌
    body = client.get("/api/poems/search?q=王维", headers=auth(token)).get_json()
    assert body["data"]["total"] == 1
    assert body["data"]["items"][0]["title"] == "山居秋暝"


def test_search_by_keyword(client, seeded):
    token = seeded["token"]
    body = client.get("/api/poems/search?keyword=月", headers=auth(token)).get_json()
    bits = {item["title"] for item in body["data"]["items"]}
    assert bits == {"水调歌头", "静夜思", "山居秋暝", "月下独酌"}
    # keyword 必须是单个汉字
    resp = client.get("/api/poems/search?keyword=月亮", headers=auth(token))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    # 令字库中不存在的单字返回空结果
    body = client.get("/api/poems/search?keyword=龙", headers=auth(token)).get_json()
    assert body["code"] == 0 and body["data"]["total"] == 0
    # 单字诗句内容检索与按令字检索结果一致
    body = client.get("/api/poems/search?content=月", headers=auth(token)).get_json()
    assert body["data"]["total"] == 4
    # LIKE 通配符按字面处理
    body = client.get("/api/poems/search?title=%25", headers=auth(token)).get_json()
    assert body["data"]["total"] == 0


def test_search_pagination(client, seeded):
    token = seeded["token"]
    body = client.get("/api/poems/search?page=1&page_size=2", headers=auth(token)).get_json()
    assert body["data"]["total"] == 5
    assert len(body["data"]["items"]) == 2
    body = client.get("/api/poems/search?page=3&page_size=2", headers=auth(token)).get_json()
    assert len(body["data"]["items"]) == 1
    resp = client.get("/api/poems/search?page_size=0", headers=auth(token))
    assert resp.status_code == 400


def test_keywords_list(client, seeded):
    token = seeded["token"]
    body = client.get("/api/poems/keywords?page_size=200", headers=auth(token)).get_json()
    playable = {item["character"] for item in body["data"]["items"]}
    assert "月" in playable and "明" in playable
    assert "花" not in playable  # 只出现 2 条诗句，低于阈值 3
    assert all(item["is_playable"] for item in body["data"]["items"])

    body = client.get("/api/poems/keywords?playable_only=false&page_size=200",
                      headers=auth(token)).get_json()
    all_chars = {item["character"]: item for item in body["data"]["items"]}
    assert all_chars["花"]["line_count"] == 2
    assert all_chars["花"]["is_playable"] is False

    body = client.get("/api/poems/keywords?search=月", headers=auth(token)).get_json()
    assert {item["character"] for item in body["data"]["items"]} == {"月"}


def test_keyword_lines(client, seeded):
    token = seeded["token"]
    body = client.get("/api/poems/keyword/月?page_size=10", headers=auth(token)).get_json()
    assert body["code"] == 0
    assert body["data"]["total"] == 5
    texts = {item["match_text"] for item in body["data"]["items"]}
    assert texts == {"明月几时有", "床前明月光", "举头望明月", "明月松间照", "举杯邀明月"}
    first = body["data"]["items"][0]
    assert first["poem"]["title"] == "水调歌头"

    resp = client.get("/api/poems/keyword/龙", headers=auth(token))
    assert resp.status_code == 404 and resp.get_json()["code"] == 5002

    resp = client.get("/api/poems/keyword/AB", headers=auth(token))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000


def test_poem_detail(client, seeded):
    token = seeded["token"]
    poem = seeded["poems"][0]
    body = client.get(f"/api/poems/{poem.id}", headers=auth(token)).get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["title"] == "水调歌头"
    assert data["verification_status"] == "UNVERIFIED"
    assert len(data["lines"]) == 4
    assert data["lines"][0]["original_text"] == "明月几时有，"
    assert data["lines"][0]["line_index"] == 0
    assert data["sources"][0]["source_name"] == "test-fixture"
    assert data["sources"][0]["verification_status"] == "UNVERIFIED"
    assert data["sources"][0]["license"] is None
    resp = client.get("/api/poems/999999", headers=auth(token))
    assert resp.status_code == 404 and resp.get_json()["code"] == 5001


# ---------- 精确匹配算法单元测试 ----------

def _find(text):
    _normalized, match_text = normalize_input(text)
    return poem_service.find_line_match(match_text)


def test_match_single_line(app, seeded):
    match = _find("床前明月光")
    assert match is not None
    assert match["line_count"] == 1
    poem = db.session.get(Poem, match["poem_id"])
    assert poem.title == "静夜思"


def test_match_couplet_with_punctuation_variants(app, seeded):
    base = _find("床前明月光，疑是地上霜。")
    variant = _find("床前明月光, 疑是地上霜!")
    spaced = _find(" 床前明月光 疑是地上霜 ")
    assert base is not None and base["line_count"] == 2
    assert base["matched_text"] == "床前明月光疑是地上霜"
    assert variant["poem_line_id"] == base["poem_line_id"]
    assert spaced["poem_line_id"] == base["poem_line_id"]


def test_match_three_lines(app, seeded):
    match = _find("床前明月光，疑是地上霜，举头望明月")
    assert match is not None and match["line_count"] == 3


def test_match_not_found(app, seeded):
    assert _find("床前明月光，低头思故乡") is None  # 不连续
    assert _find("床前明月光，把酒问青天") is None  # 跨作品拼接
    assert _find("青天不知天上宫阙") is None        # 从句子中间开始
    assert _find("明月几时有把酒问青天不知天上宫阙今夕是何年明月") is None  # 超出作品长度
    assert _find("根本不存在的诗句") is None


def test_match_no_fuzzy_allowed(app, seeded):
    # 错字 / 同音字 / 简体繁体不匹配
    assert _find("床前明月光，疑是地上双") is None
    assert _find("牀前明月光") is None  # 测试夹具是简体"床"


def test_match_tie_break_shortest_span_then_lowest_poem(app, seeded):
    # 构造：poem A（id 更小）需要 3 句拼接才能命中；poem B（id 更大）1 句即命中
    def add_poem(title, lines):
        content = "".join(lines)
        poem = Poem(
            title=title, author="测试", dynasty="唐", genre="诗", content=content,
            normalized_content=content, source="test-fixture",
            content_hash=hashlib.sha256(content.encode()).hexdigest(),
            created_at=utcnow(),
        )
        db.session.add(poem)
        db.session.flush()
        for idx, match_text in enumerate(lines):
            db.session.add(PoemLine(
                poem_id=poem.id, line_index=idx, original_text=match_text,
                normalized_text=match_text, match_text=match_text,
            ))
        db.session.commit()
        return poem

    poem_a = add_poem("甲", ["海上", "生明月"])
    poem_b = add_poem("乙", ["海上生明月"])
    match = _find("海上生明月")
    assert match["poem_id"] == poem_b.id  # 最短句段优先
    assert match["line_count"] == 1

    # 再插入与 poem_b 同句的 poem_c（id 更大）→ 取句数相同时 poem_id 最小
    poem_c = add_poem("丙", ["海上生明月"])
    match = _find("海上生明月")
    assert match["poem_id"] == poem_b.id
    assert poem_c.id > poem_b.id > poem_a.id
