"""测试公共辅助：用户注册/登录、诗词/令字数据种子、通用 API 调用。"""
import hashlib
import itertools
from typing import Dict, List, Optional

from app.extensions import db
from app.models import Keyword, Poem, PoemLine, PoemLineKeyword, PoemSource
from app.utils.clock import utcnow
from app.utils.text_norm import normalize_text, split_poem_content

DEFAULT_PASSWORD = "passw0rd123"
_request_counter = itertools.count(1)


def register(client, username="alice", password=DEFAULT_PASSWORD):
    return client.post("/api/auth/register", json={
        "username": username, "password": password, "confirm_password": password,
    })


def login(client, username="alice", password=DEFAULT_PASSWORD) -> str:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    body = resp.get_json()
    assert body["code"] == 0, body
    return body["data"]["token"]


def auth(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_user(client, username="alice", password=DEFAULT_PASSWORD):
    """注册并登录，返回 (user_id, token)。"""
    resp = register(client, username, password)
    assert resp.get_json()["code"] == 0, resp.get_json()
    user_id = resp.get_json()["data"]["user"]["id"]
    return user_id, login(client, username, password)


def new_request_id(prefix: str = "req") -> str:
    return f"{prefix}-{next(_request_counter)}"


# ---------- 诗词/令字测试种子 ----------

SEED_POEMS = [
    {
        "title": "水调歌头", "author": "苏轼", "dynasty": "宋", "genre": "词",
        "content": "明月几时有，把酒问青天。\n不知天上宫阙，今夕是何年。",
    },
    {
        "title": "静夜思", "author": "李白", "dynasty": "唐", "genre": "诗",
        "content": "床前明月光，疑是地上霜。\n举头望明月，低头思故乡。",
    },
    {
        "title": "春晓", "author": "孟浩然", "dynasty": "唐", "genre": "诗",
        "content": "春眠不觉晓，处处闻啼鸟。\n夜来风雨声，花落知多少。",
    },
    {
        "title": "山居秋暝", "author": "王维", "dynasty": "唐", "genre": "诗",
        "content": "空山新雨后，天气晚来秋。\n明月松间照，清泉石上流。",
    },
    {
        "title": "月下独酌", "author": "李白", "dynasty": "唐", "genre": "诗",
        "content": "花间一壶酒，独酌无相亲。\n举杯邀明月，对影成三人。",
    },
]


def seed_poems(app) -> List[Poem]:
    """插入一组真实古诗测试数据，并构建 keywords / poem_line_keywords。

    is_playable 阈值取 app.config['KEYWORD_PLAYABLE_MIN_LINES']（测试中为 3）。
    """
    min_lines = int(app.config["KEYWORD_PLAYABLE_MIN_LINES"])
    poems: List[Poem] = []
    for item in SEED_POEMS:
        content = item["content"]
        poem = Poem(
            title=item["title"], author=item["author"], dynasty=item["dynasty"],
            genre=item["genre"], content=content,
            normalized_content=normalize_text(content, keep_newlines=True),
            source="test-fixture",
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            quality_flag="OK", quality_note=None, created_at=utcnow(),
        )
        db.session.add(poem)
        db.session.flush()
        db.session.add(PoemSource(
            poem_id=poem.id, source_name="test-fixture",
            source_url="https://example.invalid/fixture", source_type="fixture",
            verification_status="UNVERIFIED", verification_note="测试夹具",
            fetched_at=utcnow(),
        ))
        for idx, seg in enumerate(split_poem_content(content)):
            db.session.add(PoemLine(
                poem_id=poem.id, line_index=idx, original_text=seg["original_text"],
                normalized_text=seg["normalized_text"], match_text=seg["match_text"],
            ))
        poems.append(poem)
    db.session.flush()

    # 构建令字索引
    lines = db.session.query(PoemLine).order_by(PoemLine.id).all()
    counts: Dict[str, int] = {}
    for line in lines:
        for ch in set(line.match_text):
            counts[ch] = counts.get(ch, 0) + 1
    kw_map: Dict[str, int] = {}
    for ch in sorted(counts):
        kw = Keyword(character=ch, line_count=counts[ch], is_playable=counts[ch] >= min_lines)
        db.session.add(kw)
        db.session.flush()
        kw_map[ch] = kw.id
    for line in lines:
        for ch in set(line.match_text):
            db.session.add(PoemLineKeyword(poem_line_id=line.id, keyword_id=kw_map[ch]))
    db.session.commit()
    return poems


def make_room(client, token, **overrides):
    payload = {"room_name": "明月几时有", "keyword_mode": "CUSTOM",
               "custom_keyword": "月", "timeout_seconds": 60}
    payload.update(overrides)
    resp = client.post("/api/rooms", json=payload, headers=auth(token))
    body = resp.get_json()
    assert body["code"] == 0, body
    return body["data"]


def start_game(client, host_token, guest_token, room_id) -> dict:
    """加入 + 开局，返回 game 对象（含 game_id 与 game data）。"""
    resp = client.post(f"/api/rooms/{room_id}/join", headers=auth(guest_token))
    assert resp.get_json()["code"] == 0, resp.get_json()
    resp = client.post(f"/api/rooms/{room_id}/start", headers=auth(host_token))
    body = resp.get_json()
    assert body["code"] == 0, body
    return body["data"]


def submit(client, token, game_id, content, request_id=None):
    return client.post(
        f"/api/games/{game_id}/submit",
        json={"content": content, "request_id": request_id or new_request_id("sub")},
        headers=auth(token),
    )


def resign(client, token, game_id, request_id=None):
    return client.post(
        f"/api/games/{game_id}/resign",
        json={"request_id": request_id or new_request_id("res")},
        headers=auth(token),
    )


def create_two_players(client):
    host_id, host_token = create_user(client, "alice")
    guest_id, guest_token = create_user(client, "bob")
    return {
        "host": {"id": host_id, "token": host_token, "username": "alice"},
        "guest": {"id": guest_id, "token": guest_token, "username": "bob"},
    }


def create_third_player(client):
    uid, token = create_user(client, "carol")
    return {"id": uid, "token": token, "username": "carol"}


def start_new_game(client, players, **room_overrides):
    """创建房间（默认 CUSTOM 令字 月、60 秒）→ guest 加入 → host 开局。

    返回 dict：room / game_id / game / first(先手) / second(后手) / host / guest。
    """
    host, guest = players["host"], players["guest"]
    room = make_room(client, host["token"], **room_overrides)
    data = start_game(client, host["token"], guest["token"], room["id"])
    game = data["game"]
    if game["current_player_id"] == host["id"]:
        first, second = host, guest
    else:
        first, second = guest, host
    return {
        "room": room,
        "game_id": data["game_id"],
        "game": game,
        "first": first,
        "second": second,
        "host": host,
        "guest": guest,
        "players": players,
    }
