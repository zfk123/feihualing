from app.extensions import db
from app.models import Game, GameMove, IdempotencyRecord, Mistake
from app.services import game_service
from tests.helpers import auth, create_third_player, resign, start_new_game, submit


def _alice_loses(env, content, keyword="月"):
    """保证 alice 是做出无效提交（判负）的玩家，返回 (g, 响应body)。"""
    client = env["client"]
    alice = env["players"]["host"]
    g = start_new_game(client, env["players"], custom_keyword=keyword, room_name="alice过错局")
    if g["first"]["id"] != alice["id"]:
        body = submit(client, g["first"]["token"], g["game_id"], "举头望明月").get_json()
        assert body["data"]["valid"] is True
    body = submit(client, alice["token"], g["game_id"], content).get_json()
    assert body["code"] == 0 and body["data"]["valid"] is False, body
    return g, body


def _alice_loses_by_duplicate(env):
    client = env["client"]
    alice = env["players"]["host"]
    bob = env["players"]["guest"]
    g = start_new_game(client, env["players"], custom_keyword="月", room_name="alice重复局")
    if g["first"]["id"] == alice["id"]:
        assert submit(client, alice["token"], g["game_id"], "明月几时有").get_json()["data"]["valid"] is True
        assert submit(client, bob["token"], g["game_id"], "举头望明月").get_json()["data"]["valid"] is True
        body = submit(client, alice["token"], g["game_id"], "明月几时有").get_json()
    else:
        assert submit(client, bob["token"], g["game_id"], "明月几时有").get_json()["data"]["valid"] is True
        body = submit(client, alice["token"], g["game_id"], "明月几时有").get_json()
    assert body["data"]["error_type"] == "DUPLICATE", body
    return g, body


def test_three_mistake_types_recorded_and_listed(env):
    client, clock = env["client"], env["clock"]
    alice = env["players"]["host"]
    clock.advance(1)
    g1, _ = _alice_loses(env, "海上生明月")
    clock.advance(1)
    g2, _ = _alice_loses(env, "春眠不觉晓")
    clock.advance(1)
    g3, _ = _alice_loses_by_duplicate(env)

    assert db.session.query(Mistake).count() == 3
    body = client.get("/api/mistakes", headers=auth(alice["token"])).get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["total"] == 3
    types = [item["error_type"] for item in data["items"]]
    assert types == ["DUPLICATE", "KEYWORD_MISSING", "POEM_NOT_FOUND"]  # 时间倒序
    by_type = {item["error_type"]: item for item in data["items"]}

    not_found = by_type["POEM_NOT_FOUND"]
    assert not_found["keyword"] == "月"
    assert not_found["original_input"] == "海上生明月"
    assert not_found["normalized_input"] == "海上生明月"
    assert not_found["error_reason"] == "诗句不存在于诗词库中"
    assert not_found["game_id"] == g1["game_id"]
    assert not_found["poem"] is None
    assert not_found["poem_line_id"] is None

    missing_kw = by_type["KEYWORD_MISSING"]
    assert missing_kw["game_id"] == g2["game_id"]
    assert "月" in missing_kw["error_reason"]
    assert missing_kw["poem"]["title"] == "春晓"
    assert missing_kw["poem_line_id"] is not None

    duplicate = by_type["DUPLICATE"]
    assert duplicate["game_id"] == g3["game_id"]
    assert duplicate["error_reason"] == "诗句已在本局使用过"
    assert duplicate["poem_line_id"] is not None

    # 筛选：按错误类型
    body = client.get("/api/mistakes?error_type=POEM_NOT_FOUND", headers=auth(alice["token"])).get_json()
    assert body["data"]["total"] == 1
    assert body["data"]["items"][0]["error_type"] == "POEM_NOT_FOUND"
    body = client.get("/api/mistakes?error_type=KEYWORD_MISSING", headers=auth(alice["token"])).get_json()
    assert body["data"]["total"] == 1
    # 筛选：按令字
    body = client.get("/api/mistakes?keyword=月", headers=auth(alice["token"])).get_json()
    assert body["data"]["total"] == 3
    body = client.get("/api/mistakes?keyword=明", headers=auth(alice["token"])).get_json()
    assert body["data"]["total"] == 0
    # 组合筛选
    body = client.get("/api/mistakes?keyword=月&error_type=DUPLICATE", headers=auth(alice["token"])).get_json()
    assert body["data"]["total"] == 1
    # 非法参数
    resp = client.get("/api/mistakes?error_type=WHATEVER", headers=auth(alice["token"]))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    resp = client.get("/api/mistakes?keyword=月亮", headers=auth(alice["token"]))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000


def test_mistake_detail_with_poem_link(env):
    client = env["client"]
    alice = env["players"]["host"]
    _, body = _alice_loses(env, "春眠不觉晓")
    game_payload = body["data"]["game"]
    mistake = db.session.query(Mistake).one()
    detail = client.get(f"/api/mistakes/{mistake.id}", headers=auth(alice["token"])).get_json()["data"]
    assert detail["error_type"] == "KEYWORD_MISSING"
    assert detail["poem"]["title"] == "春晓"
    assert detail["poem"]["author"] == "孟浩然"
    assert detail["poem_line_text"] == "春眠不觉晓，"
    assert game_payload["end_reason"] == "MISSING_KEYWORD"


def test_mistakes_isolated_between_users(env):
    client = env["client"]
    alice = env["players"]["host"]
    bob = env["players"]["guest"]
    _alice_loses(env, "海上生明月")
    mistake = db.session.query(Mistake).one()
    # bob 看不到 alice 的错题
    body = client.get("/api/mistakes", headers=auth(bob["token"])).get_json()
    assert body["data"]["total"] == 0
    for method in ("get", "delete"):
        resp = getattr(client, method)(f"/api/mistakes/{mistake.id}", headers=auth(bob["token"]))
        assert resp.status_code == 404 and resp.get_json()["code"] == 4001
    # alice 的记录未被删除
    assert db.session.get(Mistake, mistake.id) is not None
    assert client.get(f"/api/mistakes/{mistake.id}", headers=auth(alice["token"])).get_json()["code"] == 0
    # 不存在的记录
    resp = client.get("/api/mistakes/999999", headers=auth(alice["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 4001
    # 未登录
    assert client.get("/api/mistakes").status_code == 401


def test_mistakes_pagination(env):
    client, clock = env["client"], env["clock"]
    alice = env["players"]["host"]
    for i in range(3):
        clock.advance(1)
        _alice_loses(env, f"不存在的诗句{i}")
    body = client.get("/api/mistakes?page=1&page_size=2", headers=auth(alice["token"])).get_json()["data"]
    assert body["total"] == 3 and len(body["items"]) == 2
    body = client.get("/api/mistakes?page=2&page_size=2", headers=auth(alice["token"])).get_json()["data"]
    assert len(body["items"]) == 1
    # 时间倒序：最新记录在前
    assert body["items"][0]["original_input"] == "不存在的诗句0"


def test_delete_mistake(env):
    client = env["client"]
    alice = env["players"]["host"]
    _alice_loses(env, "海上生明月")
    mistake = db.session.query(Mistake).one()
    resp = client.delete(f"/api/mistakes/{mistake.id}", headers=auth(alice["token"]))
    assert resp.get_json()["code"] == 0
    assert db.session.get(Mistake, mistake.id) is None
    resp = client.get(f"/api/mistakes/{mistake.id}", headers=auth(alice["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 4001
    resp = client.delete(f"/api/mistakes/{mistake.id}", headers=auth(alice["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 4001
    stats = client.get("/api/users/statistics", headers=auth(alice["token"])).get_json()["data"]
    assert stats["mistake_count"] == 0


def test_retry_invalid_submit_does_not_duplicate_mistake(env, events):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"])
    first = g["first"]
    resp1 = submit(client, first["token"], g["game_id"], "海上生明月", request_id="retry-invalid-1")
    body1 = resp1.get_json()
    assert body1["data"]["error_type"] == "POEM_NOT_FOUND"
    clock.advance(10)
    # 网络重试：同一 request_id 重放
    resp2 = submit(client, first["token"], g["game_id"], "海上生明月", request_id="retry-invalid-1")
    assert resp2.status_code == 200
    assert resp2.get_json() == body1
    assert db.session.query(Mistake).count() == 1
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 1
    assert db.session.query(IdempotencyRecord).count() == 1
    assert [e[0] for e in events].count("game_finished") == 1
    finished_at = db.session.get(Game, g["game_id"]).finished_at
    assert finished_at == clock.current - __import__("datetime").timedelta(seconds=10)


def test_retry_valid_submit_replays_original_outcome(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"])
    first, second = g["first"], g["second"]
    resp1 = submit(client, first["token"], g["game_id"], "举头望明月", request_id="valid-retry-1")
    body1 = resp1.get_json()
    assert body1["data"]["valid"] is True
    # 对手已经落子之后再重放提交请求 → 返回最初结果
    body2 = submit(client, second["token"], g["game_id"], "明月松间照").get_json()
    assert body2["data"]["valid"] is True
    replay = submit(client, first["token"], g["game_id"], "举头望明月", request_id="valid-retry-1").get_json()
    assert replay == body1
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 2
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.turn_number == 3


def test_same_wrong_content_different_requests_create_multiple_mistakes(env):
    alice = env["players"]["host"]
    _alice_loses(env, "海上生明月")
    _alice_loses(env, "海上生明月")
    assert db.session.query(Mistake).filter_by(user_id=alice["id"]).count() == 2


def test_timeout_and_resign_do_not_create_mistakes(env, clock):
    client = env["client"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    clock.advance(31)
    game_service.sweep_expired(clock.current)
    g2 = start_new_game(client, env["players"], room_name="放弃不记错题")
    resign(client, g2["first"]["token"], g2["game_id"], "resign-no-mistake")
    assert db.session.query(Mistake).count() == 0


def _bob_loses(env, content):
    client = env["client"]
    bob = env["players"]["guest"]
    g = start_new_game(client, env["players"], custom_keyword="月", room_name="bob过错局")
    if g["first"]["id"] != bob["id"]:
        body = submit(client, g["first"]["token"], g["game_id"], "举头望明月").get_json()
        assert body["data"]["valid"] is True
    body = submit(client, bob["token"], g["game_id"], content).get_json()
    assert body["code"] == 0 and body["data"]["valid"] is False, body
    return g, body


def test_clear_all_mistakes_only_own(env):
    client, clock = env["client"], env["clock"]
    alice, bob = env["players"]["host"], env["players"]["guest"]
    _alice_loses(env, "海上生明月")
    clock.advance(1)
    _alice_loses(env, "春眠不觉晓")
    clock.advance(1)
    _bob_loses(env, "根本不存在的诗句")
    assert db.session.query(Mistake).filter_by(user_id=alice["id"]).count() == 2
    assert db.session.query(Mistake).filter_by(user_id=bob["id"]).count() == 1

    # 未登录不可清空
    resp = client.delete("/api/mistakes")
    assert resp.status_code == 401 and resp.get_json()["code"] == 1001

    # alice 清空全部错题：返回删除条数，仅影响本人
    resp = client.delete("/api/mistakes", headers=auth(alice["token"]))
    body = resp.get_json()
    assert resp.status_code == 200 and body["code"] == 0
    assert body["data"] == {"deleted": 2}
    db.session.expire_all()
    assert db.session.query(Mistake).filter_by(user_id=alice["id"]).count() == 0
    assert db.session.query(Mistake).filter_by(user_id=bob["id"]).count() == 1
    assert client.get("/api/mistakes", headers=auth(alice["token"])).get_json()["data"]["total"] == 0
    stats = client.get("/api/users/statistics", headers=auth(alice["token"])).get_json()["data"]
    assert stats["mistake_count"] == 0

    # 重复清空幂等（deleted=0）
    resp = client.delete("/api/mistakes", headers=auth(alice["token"]))
    assert resp.get_json()["data"] == {"deleted": 0}
    # bob 的记录仍可查询与按 id 访问
    bob_list = client.get("/api/mistakes", headers=auth(bob["token"])).get_json()["data"]
    assert bob_list["total"] == 1
    bob_mistake_id = bob_list["items"][0]["id"]
    assert client.get(f"/api/mistakes/{bob_mistake_id}", headers=auth(bob["token"])).status_code == 200
