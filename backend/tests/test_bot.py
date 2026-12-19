import time

import pytest

from app.extensions import db
from app.models import Game, GameMove, GamePlayer, GameRoom, Keyword, Poem, PoemLine, PoemLineKeyword, User
from app.services import bot_service, game_service, room_service
from app.utils.clock import utcnow
from tests.helpers import auth, create_user, make_room, seed_poems, submit


@pytest.fixture()
def bot_env(app, client, clock):
    seed_poems(app)
    uid, token = create_user(client, "alice")
    return {"app": app, "client": client, "clock": clock, "uid": uid, "token": token}


def _create_room_with_bot(env, **overrides):
    client, token = env["client"], env["token"]
    room = make_room(client, token, **overrides)
    resp = client.post(f"/api/rooms/{room['id']}/add-bot", headers=auth(token))
    body = resp.get_json()
    assert body["code"] == 0, body
    return body["data"]


def _start(env, room_id, human_first=True, monkeypatch=None):
    """开始人机对局；按需强制先手（players 顺序为 [host(人类), bot]）。"""
    if monkeypatch is not None:
        monkeypatch.setattr(room_service.secrets, "choice",
                            lambda seq: seq[0] if human_first else seq[-1])
    data = env["client"].post(f"/api/rooms/{room_id}/start",
                              headers=auth(env["token"])).get_json()["data"]
    return data["game_id"]


# ---------- 邀请入座 ----------

def test_add_bot_to_room_and_idempotent(bot_env):
    room = _create_room_with_bot(bot_env)
    assert room["player_count"] == 2
    bots = [p for p in room["players"] if p["is_bot"]]
    assert len(bots) == 1
    assert bots[0]["username"] in bot_service.BOT_NAME_POOL
    assert bots[0]["is_host"] is False
    assert room["host"]["is_bot"] is False
    # 幂等：重复邀请不新增成员
    again = bot_env["client"].post(f"/api/rooms/{room['id']}/add-bot",
                                   headers=auth(bot_env["token"])).get_json()["data"]
    assert again["player_count"] == 2
    assert db.session.query(User).filter_by(is_bot=True).count() == 1
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 2
    # 机器人账号不可被正常登录（密码未知即随机）
    db_bot = db.session.get(User, bots[0]["id"])
    assert db_bot.is_bot is True and db_bot.is_active is True


def test_add_bot_permissions_and_state(bot_env):
    client, token = bot_env["client"], bot_env["token"]
    room = make_room(client, token)
    other_id, other_token = create_user(client, "bob")
    # 非房主不能邀请
    resp = client.post(f"/api/rooms/{room['id']}/add-bot", headers=auth(other_token))
    assert resp.status_code == 403 and resp.get_json()["code"] == 2004
    # 不存在的房间
    resp = client.post("/api/rooms/99999/add-bot", headers=auth(token))
    assert resp.status_code == 404 and resp.get_json()["code"] == 2001
    # 未登录
    assert client.post(f"/api/rooms/{room['id']}/add-bot").status_code == 401
    # 真人满员后不能再邀请机器人
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(other_token))
    resp = client.post(f"/api/rooms/{room['id']}/add-bot", headers=auth(token))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2002
    # 已开局后不能邀请
    room2 = make_room(client, token, room_name="人机第二间")
    client.post(f"/api/rooms/{room2['id']}/add-bot", headers=auth(token))
    client.post(f"/api/rooms/{room2['id']}/start", headers=auth(token))
    resp = client.post(f"/api/rooms/{room2['id']}/add-bot", headers=auth(token))
    assert resp.status_code == 409 and resp.get_json()["code"] == 2003


def test_bot_usernames_unique_and_from_pool(bot_env):
    names = set()
    for i in range(4):
        room = _create_room_with_bot(bot_env, room_name=f"昵称测试{i}")
        bot = [p for p in room["players"] if p["is_bot"]][0]
        names.add(bot["username"])
    assert len(names) == 4
    for name in names:
        base = name.rstrip("0123456789")
        assert base in bot_service.BOT_NAME_POOL


# ---------- 自动应战 ----------

def test_bot_move_basic_turn_cycle(bot_env, monkeypatch):
    """人类先手：人类提交 → 机器人自动选句有效作答 → 回到人类回合。"""
    client = bot_env["client"]
    room = _create_room_with_bot(bot_env)
    bot_id = [p for p in room["players"] if p["is_bot"]][0]["id"]
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)
    assert db.session.get(Game, game_id).current_player_id == bot_env["uid"]

    body = submit(client, bot_env["token"], game_id, "举头望明月").get_json()
    assert body["data"]["valid"] is True
    db.session.expire_all()
    db_game = db.session.get(Game, game_id)
    assert db_game.current_player_id == bot_id

    # 测试配置关闭自动调度（BOT_AUTO_MOVE_ENABLED=False）：手动触发机器人落子
    assert bot_service.perform_bot_move(game_id) is True
    db.session.expire_all()
    db_game = db.session.get(Game, game_id)
    assert db_game.current_player_id == bot_env["uid"]
    assert db_game.turn_number == 3
    moves = db.session.query(GameMove).filter_by(game_id=game_id).order_by(GameMove.id).all()
    assert len(moves) == 2
    bot_move = moves[1]
    assert bot_move.player_id == bot_id and bot_move.is_valid is True
    assert "月" in bot_move.matched_text
    assert bot_move.matched_text != "举头望明月"
    assert bot_move.poem_line_id is not None


def test_bot_moves_first_when_chosen(bot_env, monkeypatch):
    client = bot_env["client"]
    room = _create_room_with_bot(bot_env)
    bot_id = [p for p in room["players"] if p["is_bot"]][0]["id"]
    game_id = _start(bot_env, room["id"], human_first=False, monkeypatch=monkeypatch)
    db.session.expire_all()
    assert db.session.get(Game, game_id).current_player_id == bot_id
    assert bot_service.perform_bot_move(game_id) is True
    db.session.expire_all()
    db_game = db.session.get(Game, game_id)
    assert db_game.current_player_id == bot_env["uid"]
    moves = db.session.query(GameMove).filter_by(game_id=game_id).all()
    assert len(moves) == 1 and moves[0].player_id == bot_id and moves[0].is_valid is True


def test_perform_bot_move_noop_when_not_bot_turn_or_finished(bot_env, monkeypatch):
    room = _create_room_with_bot(bot_env)
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)
    # 人类回合：不动作
    assert bot_service.perform_bot_move(game_id) is False
    assert db.session.query(GameMove).filter_by(game_id=game_id).count() == 0
    # 游戏结束后：不动作
    body = submit(bot_env["client"], bot_env["token"], game_id, "根本不存在的诗句").get_json()
    assert body["data"]["game"]["status"] == "FINISHED"
    assert bot_service.perform_bot_move(game_id) is False
    # 不存在的对局
    assert bot_service.perform_bot_move(999999) is False


def test_bot_plays_rounds_without_duplicates_and_resigns_when_exhausted(bot_env, monkeypatch):
    """夹具中含「月」的可答单句共 5 条：双方交替消耗后机器人无句可答 → 主动认输。"""
    client = bot_env["client"]
    room = _create_room_with_bot(bot_env)
    bot_id = [p for p in room["players"] if p["is_bot"]][0]["id"]
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)

    def used_texts():
        db.session.expire_all()
        return {t for (t,) in db.session.query(GameMove.matched_text).filter_by(game_id=game_id).all() if t}

    candidate_lines = ["明月几时有", "床前明月光", "举头望明月", "明月松间照", "举杯邀明月"]
    for step in range(4):
        db.session.expire_all()
        db_game = db.session.get(Game, game_id)
        if db_game.status != "PLAYING":
            break
        assert db_game.current_player_id == bot_env["uid"], f"第 {step} 轮应轮到人类"
        remaining = [line for line in candidate_lines if line not in used_texts()]
        assert remaining, "人类应仍有可答诗句"
        body = submit(client, bot_env["token"], game_id, remaining[0]).get_json()
        assert body["data"]["valid"] is True, body
        db.session.expire_all()
        if db.session.get(Game, game_id).current_player_id != bot_id:
            break
        assert bot_service.perform_bot_move(game_id) is True

    db.session.expire_all()
    db_game = db.session.get(Game, game_id)
    moves = db.session.query(GameMove).filter_by(game_id=game_id).order_by(GameMove.id).all()
    valid_texts = [m.matched_text for m in moves if m.is_valid]
    assert len(valid_texts) == len(set(valid_texts))  # 机器人从不重复
    assert all(m.is_valid for m in moves)
    bot_moves = [m for m in moves if m.player_id == bot_id]
    assert len(bot_moves) == 2  # 3 句人类 + 2 句机器人消耗完 5 条候选
    assert all("月" in m.matched_text for m in bot_moves)
    # 无句可答 → 机器人认输
    assert db_game.status == "FINISHED"
    assert db_game.end_reason == "RESIGNED"
    assert db_game.loser_id == bot_id
    assert db_game.winner_id == bot_env["uid"]


def test_bot_selection_avoids_tainted_and_overlength_lines(bot_env, monkeypatch):
    """选句优先避开念白/校勘标记行，且排除超出提交长度上限的候选行。"""
    app = bot_env["app"]
    kw = db.session.query(Keyword).filter_by(character="月").first()
    poem = Poem(
        title="残句测试", author="佚名", dynasty="唐", genre="诗",
        content="□明月长空。\n月满西楼。",
        normalized_content="□明月长空。\n月满西楼。",
        source="test-fixture", content_hash="taint-test-hash", quality_flag="OK",
        created_at=utcnow(),
    )
    db.session.add(poem)
    db.session.flush()
    tainted = PoemLine(poem_id=poem.id, line_index=0, original_text="□明月长空。",
                       normalized_text="□明月长空。", match_text="明月长空")
    clean = PoemLine(poem_id=poem.id, line_index=1, original_text="月满西楼。",
                     normalized_text="月满西楼。", match_text="月满西楼")
    db.session.add_all([tainted, clean])
    db.session.flush()
    for line in (tainted, clean):
        db.session.add(PoemLineKeyword(poem_line_id=line.id, keyword_id=kw.id))
    db.session.commit()

    room = _create_room_with_bot(bot_env)
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)
    db.session.expire_all()
    game = db.session.get(Game, game_id)
    picked = {bot_service.choose_bot_line(game) for _ in range(20)}
    assert picked and all("□" not in t for t in picked)
    assert all("月" in t for t in picked)
    # 汉字上限收紧 → 全部候选超限
    monkeypatch.setitem(app.config, "MAX_SUBMIT_HANZI", 3)
    db.session.expire_all()
    assert bot_service.choose_bot_line(db.session.get(Game, game_id)) is None
    # 还原汉字上限，收紧原始文本上限 → 全部候选超限
    monkeypatch.setitem(app.config, "MAX_SUBMIT_HANZI", 50)
    monkeypatch.setitem(app.config, "MAX_SUBMIT_RAW_CHARS", 4)
    db.session.expire_all()
    assert bot_service.choose_bot_line(db.session.get(Game, game_id)) is None


def test_bot_resigns_when_all_candidates_overlength(bot_env, monkeypatch):
    app = bot_env["app"]
    room = _create_room_with_bot(bot_env)
    bot_id = [p for p in room["players"] if p["is_bot"]][0]["id"]
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)
    body = submit(bot_env["client"], bot_env["token"], game_id, "举头望明月").get_json()
    assert body["data"]["valid"] is True
    monkeypatch.setitem(app.config, "MAX_SUBMIT_HANZI", 3)
    assert bot_service.perform_bot_move(game_id) is True
    db.session.expire_all()
    db_game = db.session.get(Game, game_id)
    assert db_game.status == "FINISHED" and db_game.end_reason == "RESIGNED"
    assert db_game.loser_id == bot_id and db_game.winner_id == bot_env["uid"]


def test_bot_retries_after_validation_error(bot_env, monkeypatch):
    """首次选句被判校验错误（如超长）时自动换句重试，不沉默到超时。"""
    room = _create_room_with_bot(bot_env)
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)
    body = submit(bot_env["client"], bot_env["token"], game_id, "举头望明月").get_json()
    assert body["data"]["valid"] is True

    real_choose = bot_service.choose_bot_line
    calls = []

    def flaky_choose(game, exclude_texts=None):
        calls.append(set(exclude_texts or set()))
        if len(calls) == 1:
            return "月" * 60  # 超过 MAX_SUBMIT_HANZI=50 → VALIDATION_ERROR
        return real_choose(game, exclude_texts=exclude_texts)

    monkeypatch.setattr(bot_service, "choose_bot_line", flaky_choose)
    assert bot_service.perform_bot_move(game_id) is True
    assert len(calls) == 2
    assert "月" * 60 in calls[1]  # 失败文本被排除后换句
    db.session.expire_all()
    db_game = db.session.get(Game, game_id)
    assert db_game.status == "PLAYING" and db_game.turn_number == 3
    moves = db.session.query(GameMove).filter_by(game_id=game_id).order_by(GameMove.id).all()
    assert len(moves) == 2 and moves[1].is_valid is True


# ---------- 调度钩子 ----------

def test_schedule_bot_move_if_needed_only_for_bot_turn(bot_env, monkeypatch):
    from app import bot_scheduler

    recorded = []
    monkeypatch.setattr(bot_scheduler, "schedule_bot_move",
                        lambda app_, game_id, delay=None: recorded.append(game_id))
    room = _create_room_with_bot(bot_env)
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)
    assert recorded == []  # 人类先手不调度
    body = submit(bot_env["client"], bot_env["token"], game_id, "举头望明月").get_json()
    assert body["data"]["valid"] is True
    assert recorded == [game_id]  # 轮到机器人 → 调度
    # 机器人落子后轮到人类 → 不再调度
    assert bot_service.perform_bot_move(game_id) is True
    assert recorded == [game_id]
    db.session.expire_all()
    db_game = db.session.get(Game, game_id)
    assert db_game.current_player_id == bot_env["uid"] and db_game.turn_number == 3


def _wait_for_bot_move(game_id, bot_id, timeout=5.0):
    """轮询等待机器人落子；每次查询后立即释放会话，避免持有写锁饿死计时线程。"""
    db.session.remove()
    deadline = time.time() + timeout
    bot_played = False
    while time.time() < deadline:
        db.session.remove()
        moves = db.session.query(GameMove).filter_by(game_id=game_id).all()
        db.session.remove()
        bot_played = any(m.player_id == bot_id and m.is_valid for m in moves)
        if bot_played:
            break
        time.sleep(0.05)
    return bot_played


def test_scheduler_timer_executes_bot_move(bot_env, monkeypatch):
    """真实调度路径：开启自动调度 + 极短延迟，人类提交后机器人自动落子。"""
    app, client = bot_env["app"], bot_env["client"]
    room = _create_room_with_bot(bot_env)
    bot_id = [p for p in room["players"] if p["is_bot"]][0]["id"]
    app.config["BOT_AUTO_MOVE_ENABLED"] = True
    app.config["BOT_MOVE_DELAY_RANGE"] = (0.05, 0.1)
    game_id = _start(bot_env, room["id"], human_first=True, monkeypatch=monkeypatch)
    body = submit(client, bot_env["token"], game_id, "举头望明月").get_json()
    assert body["data"]["valid"] is True
    assert _wait_for_bot_move(game_id, bot_id), "机器人应已自动落子"
    db.session.remove()
    db_game = db.session.get(Game, game_id)
    assert db_game.current_player_id == bot_env["uid"]


def test_scheduler_runs_when_bot_starts_first(bot_env, monkeypatch):
    """机器人先手：开局即调度自动落子。"""
    app, client = bot_env["app"], bot_env["client"]
    room = _create_room_with_bot(bot_env)
    bot_id = [p for p in room["players"] if p["is_bot"]][0]["id"]
    app.config["BOT_AUTO_MOVE_ENABLED"] = True
    app.config["BOT_MOVE_DELAY_RANGE"] = (0.05, 0.1)
    game_id = _start(bot_env, room["id"], human_first=False, monkeypatch=monkeypatch)
    assert _wait_for_bot_move(game_id, bot_id), "机器人先手应自动落子"
    db.session.remove()
    db_game = db.session.get(Game, game_id)
    assert db_game.current_player_id == bot_env["uid"]
    assert db_game.turn_number == 2


# ---------- 机器人账号复用与定时清理 ----------

def test_add_bot_reuses_idle_bot_and_leaving_dissolves_room(bot_env):
    """真人离开仅剩机器人的等待房间时房间解散；新房间优先复用空闲机器人账号。"""
    client, token = bot_env["client"], bot_env["token"]
    room = _create_room_with_bot(bot_env, room_name="复用测试一")
    bot = [p for p in room["players"] if p["is_bot"]][0]
    resp = client.post(f"/api/rooms/{room['id']}/leave", headers=auth(token))
    assert resp.get_json()["code"] == 0, resp.get_json()
    db.session.expire_all()
    assert db.session.query(GameRoom).filter_by(id=room["id"]).count() == 0
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 0
    assert db.session.get(User, bot["id"]) is not None

    bot_env["clock"].advance(30)
    room2 = _create_room_with_bot(bot_env, room_name="复用测试二")
    bot2 = [p for p in room2["players"] if p["is_bot"]][0]
    assert bot2["id"] == bot["id"]
    assert bot2["username"] == bot["username"]
    assert db.session.query(User).filter_by(is_bot=True).count() == 1


def test_cleanup_inactive_bots_removes_only_stale_orphans(bot_env, monkeypatch):
    """清理任务只删除超期且无任何对局/房间关联的机器人账号，保护活跃与历史账号。"""
    from datetime import timedelta

    client, token = bot_env["client"], bot_env["token"]
    now = bot_env["clock"].current

    # 等待房间中的机器人（活跃）
    room_waiting = _create_room_with_bot(bot_env, room_name="等待中的房间")
    waiting_bot_id = [p for p in room_waiting["players"] if p["is_bot"]][0]["id"]

    # 另一间等待房间的机器人（稍后进入历史对局）
    room_history = _create_room_with_bot(bot_env, room_name="历史对局房间")
    history_bot_id = [p for p in room_history["players"] if p["is_bot"]][0]["id"]

    # 两间房间的机器人都占座时再开一间，必然新建机器人；随后真人离开形成孤儿机器人
    room_orphan = _create_room_with_bot(bot_env, room_name="孤儿机器人房间")
    orphan_bot_id = [p for p in room_orphan["players"] if p["is_bot"]][0]["id"]
    assert orphan_bot_id != history_bot_id
    client.post(f"/api/rooms/{room_orphan['id']}/leave", headers=auth(token))

    # 结束对局，保留历史记录关联的机器人
    game_id = _start(bot_env, room_history["id"], human_first=True, monkeypatch=monkeypatch)
    body = submit(client, bot_env["token"], game_id, "根本不存在的诗句").get_json()
    assert body["data"]["game"]["status"] == "FINISHED"

    stale = now - timedelta(days=2)
    for bot_id in (waiting_bot_id, history_bot_id, orphan_bot_id):
        bot = db.session.get(User, bot_id)
        bot.updated_at = stale
    db.session.commit()

    removed = bot_service.cleanup_inactive_bots(now=now, ttl_seconds=24 * 3600)
    assert removed == 1
    db.session.expire_all()
    assert db.session.get(User, orphan_bot_id) is None
    assert db.session.get(User, waiting_bot_id) is not None
    assert db.session.get(User, history_bot_id) is not None
    # 历史对局仍可正常读取，对手信息不丢失
    detail = client.get(f"/api/games/{game_id}", headers=auth(bot_env["token"])).get_json()
    assert detail["code"] == 0
    assert detail["data"]["player2"]["id"] == history_bot_id


def test_cleanup_inactive_bots_keeps_recent_and_respects_batch_limit(bot_env):
    """未超期的孤儿机器人保留；超过批量上限时分批清理。"""
    from datetime import timedelta

    client, token = bot_env["client"], bot_env["token"]
    now = bot_env["clock"].current

    room_ids = []
    bot_ids = []
    # 同时开两间等待房间，确保创建两个不同的机器人账号
    for idx in range(2):
        room = _create_room_with_bot(bot_env, room_name=f"批量清理{idx}")
        room_ids.append(room["id"])
        bot_ids.append([p for p in room["players"] if p["is_bot"]][0]["id"])
    assert len(set(bot_ids)) == 2

    # 再建一个最近活跃的孤儿机器人
    room_recent = _create_room_with_bot(bot_env, room_name="最近孤儿")
    recent_bot_id = [p for p in room_recent["players"] if p["is_bot"]][0]["id"]
    room_ids.append(room_recent["id"])
    for rid in room_ids:
        client.post(f"/api/rooms/{rid}/leave", headers=auth(token))

    stale = now - timedelta(days=3)
    for bot_id in bot_ids:
        db.session.get(User, bot_id).updated_at = stale
    db.session.commit()

    assert bot_service.cleanup_inactive_bots(
        now=now, ttl_seconds=24 * 3600, limit=1) == 1
    assert bot_service.cleanup_inactive_bots(
        now=now, ttl_seconds=24 * 3600, limit=1) == 1
    assert bot_service.cleanup_inactive_bots(
        now=now, ttl_seconds=24 * 3600, limit=1) == 0
    db.session.expire_all()
    for bot_id in bot_ids:
        assert db.session.get(User, bot_id) is None
    assert db.session.get(User, recent_bot_id) is not None
