"""人机对战难度分级（机器人最多作答句数）测试。"""
import hashlib

from app.extensions import db
from app.models import Game, GameMove, GamePlayer, GameRoom, Keyword, Poem, PoemLine, PoemLineKeyword
from app.services import bot_service, room_service
from app.utils.clock import utcnow
from tests.helpers import auth, make_room, start_new_game, submit


def _add_extra_month_lines(count=8):
    """追加若干含“月”的诗句，避免测试中机器人因候选耗尽而非难度上限认输。"""
    keyword = db.session.query(Keyword).filter_by(character="月").first()
    content = "\n".join(f"月{chr(0x4E00 + i)}测试句，" for i in range(count))
    poem = Poem(
        title="难度测试诗", author="测试", dynasty="唐", genre="诗", content=content,
        normalized_content=content, source="test-fixture",
        content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        created_at=utcnow(),
    )
    db.session.add(poem)
    db.session.flush()
    texts = []
    for i in range(count):
        text = f"月{chr(0x4E00 + i)}测试句"
        line = PoemLine(
            poem_id=poem.id, line_index=i, original_text=text + "，",
            normalized_text=text + "，", match_text=text,
        )
        db.session.add(line)
        db.session.flush()
        db.session.add(PoemLineKeyword(poem_line_id=line.id, keyword_id=keyword.id))
        texts.append(text)
    db.session.commit()
    return texts


def test_bot_difficulty_default_validation_and_update(env):
    client = env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    assert bot_service.BOT_DIFFICULTY_MAX_MOVES == {"EASY": 3, "NORMAL": 5, "HARD": 8}

    # 未传 difficulty 时默认普通
    room = make_room(client, host["token"], room_name="默认难度")
    body = client.post(f"/api/rooms/{room['id']}/add-bot", headers=auth(host["token"])).get_json()
    assert body["code"] == 0
    assert body["data"]["bot_difficulty"] == "NORMAL"
    # 详情同样返回难度
    detail = client.get(f"/api/rooms/{room['id']}", headers=auth(host["token"])).get_json()
    assert detail["data"]["bot_difficulty"] == "NORMAL"

    # 显式难度（大小写兼容）
    room_easy = make_room(client, host["token"], room_name="简单难度")
    body = client.post(f"/api/rooms/{room_easy['id']}/add-bot",
                       json={"difficulty": "easy"}, headers=auth(host["token"])).get_json()
    assert body["code"] == 0 and body["data"]["bot_difficulty"] == "EASY"
    # 已有机器人时重复邀请幂等，不改变难度
    again = client.post(f"/api/rooms/{room_easy['id']}/add-bot",
                        json={"difficulty": "HARD"}, headers=auth(host["token"])).get_json()
    assert again["code"] == 0 and again["data"]["bot_difficulty"] == "EASY"

    # 非法难度校验
    room_bad = make_room(client, host["token"], room_name="非法难度")
    for bad in ["IMPOSSIBLE", 123, "  "]:
        if bad == "  ":
            # 空字符串/空白按默认难度处理
            body = client.post(f"/api/rooms/{room_bad['id']}/add-bot",
                               json={"difficulty": bad}, headers=auth(host["token"])).get_json()
            assert body["code"] == 0 and body["data"]["bot_difficulty"] == "NORMAL"
            break
        resp = client.post(f"/api/rooms/{room_bad['id']}/add-bot",
                           json={"difficulty": bad}, headers=auth(host["token"]))
        assert resp.status_code == 400 and resp.get_json()["code"] == 1000

    # 房主可在等待页修改机器人难度；非房主与非法值被拒绝
    room_edit = make_room(client, host["token"], room_name="修改难度")
    client.post(f"/api/rooms/{room_edit['id']}/add-bot",
                json={"difficulty": "EASY"}, headers=auth(host["token"]))
    body = client.post(f"/api/rooms/{room_edit['id']}/update",
                       json={"bot_difficulty": "HARD"}, headers=auth(host["token"])).get_json()
    assert body["code"] == 0 and body["data"]["bot_difficulty"] == "HARD"
    resp = client.post(f"/api/rooms/{room_edit['id']}/update",
                       json={"bot_difficulty": "OTHER"}, headers=auth(host["token"]))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    resp = client.post(f"/api/rooms/{room_edit['id']}/update",
                       json={"bot_difficulty": "EASY"}, headers=auth(guest["token"]))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2004


def test_bot_easy_resigns_after_max_moves_and_human_wins(env, monkeypatch):
    client = env["client"]
    host = env["players"]["host"]
    extra_lines = _add_extra_month_lines(8)
    room = make_room(client, host["token"], room_name="简单人机局")
    with_bot = client.post(f"/api/rooms/{room['id']}/add-bot",
                           json={"difficulty": "EASY"}, headers=auth(host["token"])).get_json()["data"]
    bot_id = [p["id"] for p in with_bot["players"] if p["is_bot"]][0]
    assert with_bot["bot_difficulty"] == "EASY"

    # 人类先手
    monkeypatch.setattr(room_service.secrets, "choice", lambda seq: seq[0])
    started = client.post(f"/api/rooms/{room['id']}/start",
                          headers=auth(host["token"])).get_json()["data"]
    game_id = started["game_id"]
    assert started["game"]["bot_difficulty"] == "EASY"
    db_game = db.session.get(Game, game_id)
    assert db_game.bot_difficulty == "EASY"

    # 机器人前三次正常作答（使用额外诗句，避免被人类消耗掉）
    bot_lines = iter(extra_lines[:3])
    called = {"count": 0}

    def fake_choose_bot_line(game, exclude_texts=None):
        called["count"] += 1
        return next(bot_lines, None)

    monkeypatch.setattr(bot_service, "choose_bot_line", fake_choose_bot_line)

    human_lines = ["床前明月光", "举头望明月", "明月松间照"]
    for line in human_lines:
        body = submit(client, host["token"], game_id, line).get_json()
        assert body["data"]["valid"] is True, body
        db.session.expire_all()
        assert db.session.get(Game, game_id).current_player_id == bot_id
        assert bot_service.perform_bot_move(game_id) is True
        db.session.expire_all()
        assert db.session.get(Game, game_id).current_player_id == host["id"]

    db.session.expire_all()
    game = db.session.get(Game, game_id)
    assert game.status == "PLAYING"
    bot_valid = db.session.query(GameMove).filter_by(
        game_id=game_id, player_id=bot_id, is_valid=True).count()
    assert bot_valid == 3
    assert called["count"] == 3

    # 人类再答一句，轮到机器人时达到 EASY 上限（3 句）→ 机器人认输，人类获胜
    body = submit(client, host["token"], game_id, "举杯邀明月").get_json()
    assert body["data"]["valid"] is True, body
    assert bot_service.perform_bot_move(game_id) is True
    db.session.expire_all()
    game = db.session.get(Game, game_id)
    assert game.status == "FINISHED"
    assert game.end_reason == "RESIGNED"
    assert game.loser_id == bot_id and game.winner_id == host["id"]
    assert game.bot_difficulty == "EASY"
    assert called["count"] == 3  # 达到上限后不再选句
    detail = client.get(f"/api/games/{game_id}", headers=auth(host["token"])).get_json()["data"]
    assert detail["bot_difficulty"] == "EASY"
    assert detail["winner_id"] == host["id"]

    # 对局结束房间回到等待且清空机器人难度，供下一局重新选择
    db.session.expire_all()
    db_room = db.session.get(GameRoom, room["id"])
    assert db_room is not None and db_room.status == "WAITING"
    assert db_room.bot_difficulty is None
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 1


def test_bot_normal_and_hard_max_moves_limits(env):
    assert bot_service.bot_max_moves("EASY") == 3
    assert bot_service.bot_max_moves("NORMAL") == 5
    assert bot_service.bot_max_moves("HARD") == 8
    assert bot_service.bot_max_moves(None) == 5
    assert bot_service.bot_max_moves("UNKNOWN") == 5


def test_human_game_has_no_bot_difficulty(env):
    client = env["client"]
    g = start_new_game(client, env["players"])
    assert g["game"]["bot_difficulty"] is None
    db.session.expire_all()
    assert db.session.get(Game, g["game_id"]).bot_difficulty is None
