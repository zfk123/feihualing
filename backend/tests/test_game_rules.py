from app.extensions import db
from app.models import Game, GameMove, Mistake
from app.utils.clock import to_ms
from tests.helpers import (
    auth,
    create_third_player,
    new_request_id,
    resign,
    start_new_game,
    submit,
)


def submit_body(env, player, game_id, content, request_id=None):
    resp = submit(env["client"], player["token"], game_id, content, request_id)
    return resp, resp.get_json()


# ---------- 有效提交 ----------

def test_game_started_payload(env):
    clock = env["clock"]
    g = start_new_game(env["client"], env["players"], timeout_seconds=45)
    game = g["game"]
    assert game["keyword"] == "月"
    assert game["timeout_seconds"] == 45
    assert game["turn_number"] == 1
    assert game["current_player_id"] == g["first"]["id"]
    assert game["turn_deadline_ms"] == to_ms(clock.current) + 45 * 1000
    assert game["players"][0]["username"] in ("alice", "bob")


def test_valid_single_line_submit(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"])
    clock.advance(5)
    resp, body = submit_body(env, g["first"], g["game_id"], "举头望明月")
    assert resp.status_code == 200 and body["code"] == 0
    data = body["data"]
    assert data["valid"] is True
    move = data["move"]
    assert move["submitted_text"] == "举头望明月"
    assert move["matched_text"] == "举头望明月"
    assert move["display_text"] == "举头望明月，"
    assert move["line_count"] == 1
    assert move["poem"]["title"] == "静夜思"
    assert move["poem"]["author"] == "李白"
    assert move["poem"]["dynasty"] == "唐"
    assert move["turn_number"] == 1
    assert move["player_id"] == g["first"]["id"]
    assert move["is_valid"] is True and move["error_type"] is None
    # 切换行动玩家并完整重置倒计时
    assert data["game"]["current_player_id"] == g["second"]["id"]
    assert data["game"]["turn_number"] == 2
    assert data["game"]["turn_deadline_ms"] == to_ms(clock.current) + 60 * 1000
    assert data["game"]["server_time_ms"] == to_ms(clock.current)

    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "PLAYING"
    assert db_game.current_player_id == g["second"]["id"]
    assert db_game.turn_number == 2
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 1
    assert db.session.query(Mistake).count() == 0


def test_valid_couplet_with_punctuation_and_whitespace(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resp, body = submit_body(env, g["first"], g["game_id"], " 床前明月光 , 疑是地上霜 ! ")
    assert body["code"] == 0 and body["data"]["valid"] is True
    move = body["data"]["move"]
    assert move["matched_text"] == "床前明月光疑是地上霜"
    assert move["line_count"] == 2
    assert move["display_text"] == "床前明月光，疑是地上霜。"
    assert move["submitted_text"] == " 床前明月光 , 疑是地上霜 ! "  # 原始输入原样保存
    assert move["normalized_text"] == "床前明月光，疑是地上霜！"


def test_valid_span_single_line_and_three_lines(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resp, body = submit_body(env, g["first"], g["game_id"], "床前明月光，疑是地上霜，举头望明月")
    assert body["data"]["valid"] is True
    assert body["data"]["move"]["line_count"] == 3


def test_deadline_reset_each_turn_not_carryover(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30)
    t0 = clock.current
    clock.advance(20)
    _, body = submit_body(env, g["first"], g["game_id"], "举头望明月")
    assert body["data"]["valid"] is True
    assert body["data"]["game"]["turn_deadline_ms"] == to_ms(t0) + 20_000 + 30_000
    clock.advance(29)  # 距新截止 1 秒，仍有效
    _, body = submit_body(env, g["second"], g["game_id"], "明月松间照")
    assert body["data"]["valid"] is True
    # 完整重置 30 秒，而不是沿用剩余 1 秒
    assert body["data"]["game"]["turn_deadline_ms"] == to_ms(clock.current) + 30_000
    assert body["data"]["game"]["turn_number"] == 3
    assert body["data"]["game"]["current_player_id"] == g["first"]["id"]


# ---------- 无效提交：三类判负并记错题 ----------

def test_poem_not_found_loses_game(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resp, body = submit_body(env, g["first"], g["game_id"], "海上生明月")
    assert resp.status_code == 200 and body["code"] == 0
    data = body["data"]
    assert data["valid"] is False
    assert data["error_type"] == "POEM_NOT_FOUND"
    assert data["error_reason"] == "诗句不存在于诗词库中"
    game = data["game"]
    assert game["status"] == "FINISHED"
    assert game["end_reason"] == "INVALID_POEM"
    assert game["winner_id"] == g["second"]["id"]
    assert game["loser_id"] == g["first"]["id"]
    assert game["finished_at"] is not None
    assert len(game["moves"]) == 1
    losing = game["moves"][0]
    assert losing["is_valid"] is False
    assert losing["error_type"] == "POEM_NOT_FOUND"
    assert losing["poem"] is None

    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED"
    assert db_game.current_player_id == g["first"]["id"]  # 回合未切换
    mistake = db.session.query(Mistake).one()
    assert mistake.user_id == g["first"]["id"]
    assert mistake.game_id == g["game_id"]
    assert mistake.keyword == "月"
    assert mistake.original_input == "海上生明月"
    assert mistake.normalized_input == "海上生明月"
    assert mistake.error_type == "POEM_NOT_FOUND"
    assert mistake.error_reason == "诗句不存在于诗词库中"
    assert mistake.poem_line_id is None


def test_missing_keyword_loses_game(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    _, body = submit_body(env, g["first"], g["game_id"], "春眠不觉晓")
    data = body["data"]
    assert data["valid"] is False
    assert data["error_type"] == "KEYWORD_MISSING"
    assert "月" in data["error_reason"]
    assert data["game"]["end_reason"] == "MISSING_KEYWORD"
    assert data["game"]["winner_id"] == g["second"]["id"]
    assert data["game"]["loser_id"] == g["first"]["id"]
    losing = data["game"]["moves"][0]
    assert losing["poem"]["title"] == "春晓"  # 能关联诗句
    assert losing["display_text"] == "春眠不觉晓，"
    mistake = db.session.query(Mistake).one()
    assert mistake.error_type == "KEYWORD_MISSING"
    assert mistake.poem_line_id is not None


def test_duplicate_poem_loses_game(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    _, body = submit_body(env, g["first"], g["game_id"], "明月几时有")
    assert body["data"]["valid"] is True
    _, body = submit_body(env, g["second"], g["game_id"], "明月几时有")
    data = body["data"]
    assert data["valid"] is False
    assert data["error_type"] == "DUPLICATE"
    assert data["error_reason"] == "诗句已在本局使用过"
    assert data["game"]["end_reason"] == "DUPLICATE_POEM"
    assert data["game"]["winner_id"] == g["first"]["id"]
    assert data["game"]["loser_id"] == g["second"]["id"]
    mistake = db.session.query(Mistake).one()
    assert mistake.user_id == g["second"]["id"]
    assert mistake.error_type == "DUPLICATE"
    assert mistake.poem_line_id is not None


def test_duplicate_via_punctuation_and_span_overlap(env):
    client = env["client"]
    # 标点差异算同一句
    g = start_new_game(client, env["players"])
    _, body = submit_body(env, g["first"], g["game_id"], "床前明月光，疑是地上霜")
    assert body["data"]["valid"] is True
    _, body = submit_body(env, g["second"], g["game_id"], "床前明月光,疑是地上霜")
    assert body["data"]["error_type"] == "DUPLICATE"

    # 把用过的句子包进长句同样判重（封堵拆段复用）
    g2 = start_new_game(client, env["players"], room_name="第二局测试")
    _, body = submit_body(env, g2["first"], g2["game_id"], "床前明月光")
    assert body["data"]["valid"] is True
    _, body = submit_body(env, g2["second"], g2["game_id"], "床前明月光，疑是地上霜")
    assert body["data"]["error_type"] == "DUPLICATE"
    assert body["data"]["game"]["end_reason"] == "DUPLICATE_POEM"


def test_duplicate_allowed_in_different_games(env):
    client = env["client"]
    g1 = start_new_game(client, env["players"])
    _, body = submit_body(env, g1["first"], g1["game_id"], "举头望明月")
    assert body["data"]["valid"] is True
    # 不同对局可以使用同一句诗
    g2 = start_new_game(client, env["players"], room_name="另一局")
    _, body = submit_body(env, g2["first"], g2["game_id"], "举头望明月")
    assert body["data"]["valid"] is True


def test_no_fuzzy_matching(env):
    client = env["client"]
    # 繁体字（夹具为简体）不自动转换
    g = start_new_game(client, env["players"])
    _, body = submit_body(env, g["first"], g["game_id"], "牀前明月光")
    assert body["data"]["error_type"] == "POEM_NOT_FOUND"
    # 错别字
    g2 = start_new_game(client, env["players"], room_name="错字局")
    _, body = submit_body(env, g2["first"], g2["game_id"], "床前明月广")
    assert body["data"]["error_type"] == "POEM_NOT_FOUND"


# ---------- 前置条件：不产生副作用 ----------

def test_not_your_turn_rejected(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    _, body = submit_body(env, g["first"], g["game_id"], "举头望明月")
    assert body["data"]["valid"] is True
    # 先手再次提交（此时应轮到后手）
    resp, body = submit_body(env, g["first"], g["game_id"], "明月松间照")
    assert resp.status_code == 409 and body["code"] == 3004
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 1
    assert db.session.query(Mistake).count() == 0
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "PLAYING" and db_game.turn_number == 2


def test_submit_after_game_finished_rejected(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    _, body = submit_body(env, g["first"], g["game_id"], "根本不存在的诗句")
    assert body["data"]["game"]["status"] == "FINISHED"
    move_count = db.session.query(GameMove).filter_by(game_id=g["game_id"]).count()
    mistake_count = db.session.query(Mistake).count()
    finished_at = db.session.get(Game, g["game_id"]).finished_at
    for player in (g["first"], g["second"]):
        resp, body = submit_body(env, player, g["game_id"], "举头望明月")
        assert resp.status_code == 409 and body["code"] == 3003
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == move_count
    assert db.session.query(Mistake).count() == mistake_count
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.finished_at == finished_at
    assert db_game.end_reason == "INVALID_POEM"


def test_non_participant_and_missing_game(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    carol = create_third_player(client)
    resp, body = submit_body(env, carol, g["game_id"], "举头望明月")
    assert resp.status_code == 403 and body["code"] == 3002
    resp, body = submit_body(env, g["first"], 999999, "举头望明月")
    assert resp.status_code == 404 and body["code"] == 3001


def test_empty_and_invalid_input_not_penalized(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    for content in ["", "   ", "，，。！", "ABC123"]:
        resp, body = submit_body(env, g["first"], g["game_id"], content)
        assert resp.status_code == 400 and body["code"] == 1000, content
    # 超长输入
    resp, body = submit_body(env, g["first"], g["game_id"], "明月" * 60)
    assert resp.status_code == 400 and body["code"] == 1000
    assert db.session.query(GameMove).count() == 0
    assert db.session.query(Mistake).count() == 0
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "PLAYING" and db_game.turn_number == 1
    # 空输入不判负，之后仍可正常提交
    _, body = submit_body(env, g["first"], g["game_id"], "举头望明月")
    assert body["data"]["valid"] is True


def test_missing_request_id_rejected(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    resp = client.post(f"/api/games/{g['game_id']}/submit",
                       json={"content": "举头望明月"}, headers=auth(g["first"]["token"]))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    assert db.session.query(GameMove).count() == 0


# ---------- 对局详情与历史 ----------

def test_game_detail_and_history(env):
    client, clock = env["client"], env["clock"]
    g = start_new_game(client, env["players"])
    _, body = submit_body(env, g["first"], g["game_id"], "床前明月光，疑是地上霜")
    assert body["data"]["valid"] is True
    clock.advance(30)
    body = resign(client, g["second"]["token"], g["game_id"], "resign-detail-1").get_json()
    assert body["code"] == 0

    # 详情
    detail = client.get(f"/api/games/{g['game_id']}",
                        headers=auth(g["first"]["token"])).get_json()["data"]
    assert detail["status"] == "FINISHED"
    assert detail["keyword"] == "月"
    assert detail["room_name"] == g["room"]["room_name"]
    assert detail["winner_id"] == g["first"]["id"]
    assert detail["loser_id"] == g["second"]["id"]
    assert detail["end_reason"] == "RESIGNED"
    assert detail["duration_seconds"] == 30
    assert len(detail["moves"]) == 1
    move = detail["moves"][0]
    assert move["submitted_text"] == "床前明月光，疑是地上霜"
    assert move["poem"]["title"] == "静夜思"
    assert move["poem"]["author"] == "李白"

    # 非参与者不可查看
    carol = create_third_player(client)
    resp = client.get(f"/api/games/{g['game_id']}", headers=auth(carol["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 3002
    resp = client.get("/api/games/999999", headers=auth(carol["token"]))
    assert resp.status_code == 404 and resp.get_json()["code"] == 3001

    # 历史列表
    win_list = client.get("/api/games", headers=auth(g["first"]["token"])).get_json()["data"]
    assert win_list["total"] == 1
    item = win_list["items"][0]
    assert item["my_result"] == "WIN"
    assert item["opponent"]["username"] == g["second"]["username"]
    assert item["keyword"] == "月"
    assert item["end_reason"] == "RESIGNED"
    lose_list = client.get("/api/games", headers=auth(g["second"]["token"])).get_json()["data"]
    assert lose_list["items"][0]["my_result"] == "LOSE"
    assert lose_list["items"][0]["opponent"]["username"] == g["first"]["username"]
    carol_list = client.get("/api/games", headers=auth(carol["token"])).get_json()["data"]
    assert carol_list["total"] == 0


def test_playing_game_in_history_has_null_result(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    body = client.get("/api/games", headers=auth(g["first"]["token"])).get_json()["data"]
    assert body["total"] == 1
    assert body["items"][0]["my_result"] is None
    assert body["items"][0]["status"] == "PLAYING"
