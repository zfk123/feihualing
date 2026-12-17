"""用户投稿诗词管理：添加/修改/删除、权限隔离、索引同步、对局与人机可用性。"""
import pytest

from app.extensions import db
from app.models import Game, GameMove, Keyword, Mistake, Poem, PoemLine, PoemLineKeyword, PoemSource
from app.services import bot_service, room_service
from tests.helpers import auth, create_user, make_room, seed_poems, start_new_game, submit

POEM_PAYLOAD = {
    "title": "新亭望月",
    "author": "投稿人",
    "dynasty": "唐",
    "genre": "诗",
    "source": "原创投稿",
    "content": "明月照新亭，清风入我怀。\n花发新枝满院香。",
}


@pytest.fixture()
def poem_env(app, client, clock):
    seed_poems(app)
    alice_id, alice_token = create_user(client, "alice")
    bob_id, bob_token = create_user(client, "bob")
    return {
        "app": app,
        "client": client,
        "clock": clock,
        "alice": {"id": alice_id, "token": alice_token, "username": "alice"},
        "bob": {"id": bob_id, "token": bob_token, "username": "bob"},
    }


def _create(client, token, **overrides):
    payload = dict(POEM_PAYLOAD)
    payload.update(overrides)
    return client.post("/api/poems", json=payload, headers=auth(token))


def _kw(character):
    db.session.expire_all()
    return db.session.query(Keyword).filter_by(character=character).first()


def test_poem_management_requires_auth(client, poem_env):
    for method, url in [
        ("get", "/api/poems/mine"),
        ("post", "/api/poems"),
        ("put", "/api/poems/1"),
        ("delete", "/api/poems/1"),
    ]:
        resp = getattr(client, method)(url, json=POEM_PAYLOAD)
        assert resp.status_code == 401, (method, url)
        assert resp.get_json()["code"] == 1001


def test_create_poem_indexes_and_library_visibility(poem_env):
    client = poem_env["client"]
    alice, bob = poem_env["alice"], poem_env["bob"]
    # 初始夹具：花出现 2 条（阈值 3，不可玩）；月出现 5 条
    assert _kw("花").line_count == 2 and _kw("花").is_playable is False
    assert _kw("月").line_count == 5 and _kw("月").is_playable is True
    assert _kw("亭") is None

    resp = _create(client, alice["token"])
    body = resp.get_json()
    assert resp.status_code == 200 and body["code"] == 0, body
    data = body["data"]
    poem_id = data["id"]
    assert data["title"] == "新亭望月"
    assert data["author"] == "投稿人"
    assert data["dynasty"] == "唐"
    assert data["genre"] == "诗"
    assert data["source"] == "原创投稿"
    assert data["created_by"] == {"id": alice["id"], "username": "alice"}
    assert data["can_manage"] is True
    assert data["quality_flag"] == "OK" and data["verification_status"] == "UNVERIFIED"
    assert [line["match_text"] for line in data["lines"]] == [
        "明月照新亭", "清风入我怀", "花发新枝满院香"]
    assert len(data["sources"]) == 1
    src = data["sources"][0]
    assert src["source_name"] == "用户投稿" and src["source_type"] == "user_submitted"
    assert "alice" in src["verification_note"] and "原创投稿" in src["verification_note"]

    # 数据库记录与关键词索引同步
    db.session.expire_all()
    poem = db.session.get(Poem, poem_id)
    assert poem.created_by_id == alice["id"]
    assert db.session.query(PoemLine).filter_by(poem_id=poem_id).count() == 3
    assert db.session.query(PoemSource).filter_by(poem_id=poem_id).count() == 1
    assert db.session.query(PoemLineKeyword).filter(
        PoemLineKeyword.poem_line_id.in_(
            db.session.query(PoemLine.id).filter_by(poem_id=poem_id))
    ).count() > 0
    assert _kw("花").line_count == 3 and _kw("花").is_playable is True
    assert _kw("月").line_count == 6 and _kw("月").is_playable is True
    assert _kw("亭").line_count == 1 and _kw("亭").is_playable is False

    # 详情：本人可管理，其他用户仅可查看
    detail_alice = client.get(f"/api/poems/{poem_id}", headers=auth(alice["token"])).get_json()["data"]
    assert detail_alice["can_manage"] is True
    detail_bob = client.get(f"/api/poems/{poem_id}", headers=auth(bob["token"])).get_json()["data"]
    assert detail_bob["can_manage"] is False
    assert detail_bob["created_by"]["username"] == "alice"

    # 诗词库检索可见，且带投稿者信息
    search = client.get("/api/poems/search?title=新亭望月", headers=auth(bob["token"])).get_json()["data"]
    assert search["total"] == 1
    item = search["items"][0]
    assert item["title"] == "新亭望月" and item["created_by"]["username"] == "alice"
    assert item["can_manage"] is False
    search_alice = client.get("/api/poems/search?title=新亭望月", headers=auth(alice["token"])).get_json()["data"]
    assert search_alice["items"][0]["can_manage"] is True

    # 我的诗词列表仅展示本人添加的作品
    mine = client.get("/api/poems/mine", headers=auth(alice["token"])).get_json()["data"]
    assert mine["total"] == 1 and mine["items"][0]["id"] == poem_id
    assert "created_at" in mine["items"][0]
    mine_bob = client.get("/api/poems/mine", headers=auth(bob["token"])).get_json()["data"]
    assert mine_bob["total"] == 0 and mine_bob["items"] == []

    # 令字索引可查新句；「花」因达到阈值成为合法令字
    lines = client.get("/api/poems/keyword/花?page_size=50", headers=auth(alice["token"])).get_json()["data"]
    assert lines["total"] == 3
    assert "花发新枝满院香" in {i["match_text"] for i in lines["items"]}
    kws = client.get("/api/poems/keywords?search=花", headers=auth(alice["token"])).get_json()["data"]
    assert kws["items"][0]["character"] == "花" and kws["items"][0]["is_playable"] is True

    # 重复作品（标题+作者+正文一致）拒绝
    dup = _create(client, alice["token"])
    assert dup.status_code == 409 and dup.get_json()["code"] == 5003


def test_create_poem_defaults_and_validation(poem_env):
    client = poem_env["client"]
    token = poem_env["alice"]["token"]
    # 作者与来源缺省
    resp = _create(client, token, title="无题小诗", author="", source="",
                   content="床前明月光，疑是地上霜。")
    body = resp.get_json()
    assert body["code"] == 0, body
    assert body["data"]["author"] == "佚名"
    assert body["data"]["source"] == "用户投稿"
    assert len(body["data"]["lines"]) == 2

    bad_cases = [
        {"title": ""},
        {"title": "标" * 256},
        {"title": "标题\n换行"},
        {"author": "作" * 121},
        {"dynasty": ""},
        {"dynasty": "朝" * 31},
        {"genre": ""},
        {"source": "来" * 256},
        {"content": ""},
        {"content": "，。！？"},
        {"content": "，。……\n！？；："},
        {"content": "字" * 81 + "。"},
        {"content": "长" * 5001},
    ]
    for patch in bad_cases:
        payload = dict(POEM_PAYLOAD)
        payload.update(patch)
        if patch.get("title") == "":
            pass
        resp = client.post("/api/poems", json=payload, headers=auth(token))
        assert resp.status_code == 400, (patch, resp.get_json())
        assert resp.get_json()["code"] == 1000, patch
    # 缺字段（None）同样校验失败
    resp = client.post("/api/poems", json={"title": "只有标题"}, headers=auth(token))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    # 失败请求不产生半成品数据
    db.session.expire_all()
    assert db.session.query(Poem).filter(Poem.title == "只有标题").count() == 0


def test_update_poem_permissions_and_index_sync(poem_env):
    client = poem_env["client"]
    alice, bob = poem_env["alice"], poem_env["bob"]
    created = _create(client, alice["token"]).get_json()["data"]
    poem_id = created["id"]

    # 非本人不能修改或删除
    resp = client.put(f"/api/poems/{poem_id}", headers=auth(bob["token"]), json={"title": "篡改"})
    assert resp.status_code == 403 and resp.get_json()["code"] == 5004
    resp = client.delete(f"/api/poems/{poem_id}", headers=auth(bob["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 5004
    # 系统导入作品不可被用户修改/删除
    seed_poem_id = db.session.query(Poem.id).filter(Poem.created_by_id.is_(None)).first()[0]
    resp = client.put(f"/api/poems/{seed_poem_id}", headers=auth(alice["token"]), json={"title": "篡改"})
    assert resp.status_code == 403 and resp.get_json()["code"] == 5004
    resp = client.delete(f"/api/poems/{seed_poem_id}", headers=auth(alice["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 5004
    # 不存在的作品
    resp = client.put("/api/poems/999999", headers=auth(alice["token"]), json={"title": "x"})
    assert resp.status_code == 404 and resp.get_json()["code"] == 5001
    resp = client.delete("/api/poems/999999", headers=auth(alice["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 5001

    # 仅改标题：正文/拆分诗句保持不变
    old_line_ids = [line["id"] for line in created["lines"]]
    resp = client.put(f"/api/poems/{poem_id}", headers=auth(alice["token"]),
                      json={"title": "新亭望月·改题"})
    body = resp.get_json()
    assert body["code"] == 0, body
    assert body["data"]["title"] == "新亭望月·改题"
    assert [line["id"] for line in body["data"]["lines"]] == old_line_ids
    assert _kw("花").line_count == 3 and _kw("花").is_playable is True

    # 修改正文：重建诗句与关键词索引
    new_content = "春风得意马蹄疾，一日看尽长安花。\n故人西辞黄鹤楼。"
    resp = client.put(f"/api/poems/{poem_id}", headers=auth(alice["token"]), json={
        "title": "及第诗", "author": "孟郊", "dynasty": "唐", "genre": "诗",
        "source": "唐诗选", "content": new_content,
    })
    body = resp.get_json()
    assert body["code"] == 0, body
    data = body["data"]
    assert data["title"] == "及第诗" and data["author"] == "孟郊" and data["source"] == "唐诗选"
    assert [line["match_text"] for line in data["lines"]] == [
        "春风得意马蹄疾", "一日看尽长安花", "故人西辞黄鹤楼"]
    # 花仍 3 条（旧 1 新 1 抵消）；月回落到初始 5 条；旧字「亭」计数归零且不可玩
    assert _kw("花").line_count == 3 and _kw("花").is_playable is True
    assert _kw("月").line_count == 5 and _kw("月").is_playable is True
    assert _kw("亭").line_count == 0 and _kw("亭").is_playable is False
    db.session.expire_all()
    assert db.session.query(PoemLine).filter_by(poem_id=poem_id).count() == 3
    assert db.session.query(PoemLine).filter(PoemLine.poem_id == poem_id,
                                             PoemLine.match_text == "明月照新亭").count() == 0
    # 旧标题查不到，新标题可查
    old_search = client.get("/api/poems/search?title=新亭望月", headers=auth(alice["token"])).get_json()["data"]
    assert old_search["total"] == 0
    new_search = client.get("/api/poems/search?title=及第诗", headers=auth(alice["token"])).get_json()["data"]
    assert new_search["total"] == 1

    # 修改为与已有作品重复 → 409
    second = _create(client, alice["token"], title="第二首", content="海上生明月，天涯共此时。").get_json()["data"]
    resp = client.put(f"/api/poems/{second['id']}", headers=auth(alice["token"]), json={
        "title": "及第诗", "author": "孟郊", "content": new_content,
    })
    assert resp.status_code == 409 and resp.get_json()["code"] == 5003
    # 校验失败不破坏原数据
    resp = client.put(f"/api/poems/{second['id']}", headers=auth(alice["token"]),
                      json={"content": ""})
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    still = client.get(f"/api/poems/{second['id']}", headers=auth(alice["token"])).get_json()["data"]
    assert still["title"] == "第二首" and len(still["lines"]) == 2


def test_delete_poem_and_game_mistake_references(poem_env):
    client = poem_env["client"]
    alice, bob = poem_env["alice"], poem_env["bob"]
    created = _create(client, alice["token"]).get_json()["data"]
    poem_id = created["id"]

    # 用新投稿的诗句进行真实对局：先手提交「明月照新亭」有效；后手提交同诗中不含令字的句子 → 判负并记错题（引用新诗句）
    players = {"host": {"id": alice["id"], "token": alice["token"], "username": "alice"},
               "guest": {"id": bob["id"], "token": bob["token"], "username": "bob"}}
    g = start_new_game(client, players, room_name="投稿对局")
    first, second = g["first"], g["second"]
    resp = submit(client, first["token"], g["game_id"], "明月照新亭")
    body = resp.get_json()
    assert body["code"] == 0 and body["data"]["valid"] is True, body
    assert body["data"]["move"]["poem"]["title"] == "新亭望月"
    resp = submit(client, second["token"], g["game_id"], "清风入我怀")
    body = resp.get_json()
    assert body["code"] == 0 and body["data"]["valid"] is False
    assert body["data"]["error_type"] == "KEYWORD_MISSING"
    assert body["data"]["game"]["status"] == "FINISHED"
    db.session.expire_all()
    move_ids = [m.id for m in db.session.query(GameMove).filter_by(game_id=g["game_id"]).all()]
    mistake = db.session.query(Mistake).filter_by(game_id=g["game_id"], user_id=second["id"]).first()
    assert mistake is not None and mistake.poem_line_id is not None

    # 作者删除投稿作品：成功，且解除历史行动/错题本对诗句的外键引用，历史仍可正常查看
    resp = client.delete(f"/api/poems/{poem_id}", headers=auth(alice["token"]))
    assert resp.status_code == 200 and resp.get_json()["code"] == 0
    db.session.expire_all()
    assert db.session.get(Poem, poem_id) is None
    assert db.session.query(PoemLine).filter_by(poem_id=poem_id).count() == 0
    assert db.session.query(PoemSource).filter_by(poem_id=poem_id).count() == 0
    assert _kw("花").line_count == 2 and _kw("花").is_playable is False
    assert _kw("月").line_count == 5 and _kw("月").is_playable is True
    assert _kw("亭").line_count == 0 and _kw("亭").is_playable is False

    detail = client.get(f"/api/games/{g['game_id']}", headers=auth(alice["token"]))
    assert detail.status_code == 200
    moves = detail.get_json()["data"]["moves"]
    assert [m["id"] for m in moves] == move_ids
    assert moves[0]["submitted_text"] == "明月照新亭" and moves[0]["poem"] is None
    assert moves[1]["submitted_text"] == "清风入我怀"
    db.session.expire_all()
    for move in db.session.query(GameMove).filter(GameMove.id.in_(move_ids)).all():
        assert move.poem_line_id is None and move.end_line_id is None
    mdetail = client.get(f"/api/mistakes/{mistake.id}", headers=auth(second["token"]))
    assert mdetail.status_code == 200
    mdata = mdetail.get_json()["data"]
    assert mdata["original_input"] == "清风入我怀" and mdata["poem"] is None
    assert mdata["poem_line_text"] is None
    db.session.expire_all()
    assert db.session.get(Mistake, mistake.id).poem_line_id is None

    # 删除后诗词库检索与我的列表均不可见；重复删除 404
    assert client.get("/api/poems/search?title=新亭望月", headers=auth(alice["token"])).get_json()["data"]["total"] == 0
    assert client.get("/api/poems/mine", headers=auth(alice["token"])).get_json()["data"]["total"] == 0
    resp = client.delete(f"/api/poems/{poem_id}", headers=auth(alice["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 5001


def test_added_poem_usable_in_game_and_by_bot(poem_env, monkeypatch):
    app, client = poem_env["app"], poem_env["client"]
    alice, bob = poem_env["alice"], poem_env["bob"]
    # 降低阈值，使新字「霓」添加后即成为可玩令字（验证新关键词入库与可玩判定）
    monkeypatch.setitem(app.config, "KEYWORD_PLAYABLE_MIN_LINES", 1)
    resp = _create(client, alice["token"], title="霓裳曲", author="投稿人", dynasty="唐",
                   genre="诗", source="", content="霓裳一曲动云天，\n霓旌摇曳下瑶台。")
    body = resp.get_json()
    assert body["code"] == 0, body
    poem_id = body["data"]["id"]
    assert _kw("霓").line_count == 2 and _kw("霓").is_playable is True

    # 1) 真人自定义令字「霓」对局：可用投稿诗句作答
    players = {"host": {"id": alice["id"], "token": alice["token"], "username": "alice"},
               "guest": {"id": bob["id"], "token": bob["token"], "username": "bob"}}
    g = start_new_game(client, players, custom_keyword="霓", room_name="霓裳真人局")
    assert g["game"]["keyword"] == "霓"
    first = g["first"]
    resp = submit(client, first["token"], g["game_id"], "霓裳一曲动云天")
    body = resp.get_json()
    assert body["code"] == 0 and body["data"]["valid"] is True, body
    move = body["data"]["move"]
    assert move["matched_text"] == "霓裳一曲动云天"
    assert move["poem"]["title"] == "霓裳曲" and move["poem"]["author"] == "投稿人"

    # 2) 人机对战：机器人可从投稿诗句中选句并成功应战
    room = make_room(client, alice["token"], room_name="霓裳人机局", custom_keyword="霓")
    add_bot = client.post(f"/api/rooms/{room['id']}/add-bot", headers=auth(alice["token"])).get_json()
    assert add_bot["code"] == 0
    bot_id = [p for p in add_bot["data"]["players"] if p.get("is_bot")][0]["id"]
    # 强制机器人先手
    monkeypatch.setattr(room_service.secrets, "choice", lambda seq: seq[-1])
    start = client.post(f"/api/rooms/{room['id']}/start", headers=auth(alice["token"])).get_json()
    bot_game_id = start["data"]["game_id"]
    db.session.expire_all()
    assert db.session.get(Game, bot_game_id).current_player_id == bot_id
    assert bot_service.perform_bot_move(bot_game_id) is True
    db.session.expire_all()
    game = db.session.get(Game, bot_game_id)
    assert game.status == "PLAYING" and game.turn_number == 2
    bot_move = db.session.query(GameMove).filter_by(game_id=bot_game_id).one()
    assert bot_move.player_id == bot_id and bot_move.is_valid is True
    assert "霓" in bot_move.matched_text
    assert bot_move.poem_line_id is not None
    db.session.expire_all()
    line = db.session.get(PoemLine, bot_move.poem_line_id)
    assert line.poem_id == poem_id
    # 机器人自动应战后轮到人类；投稿诗句在历史序列化中正常显示
    detail = client.get(f"/api/games/{bot_game_id}", headers=auth(alice["token"])).get_json()["data"]
    assert detail["moves"][0]["poem"]["title"] == "霓裳曲"
