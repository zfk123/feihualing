"""并发测试：线程 + Barrier 模拟同时到达的请求，验证单次结算/无覆盖/无重复记录。"""
import threading

from app.extensions import db
from app.models import Game, GameMove, IdempotencyRecord, Mistake
from app.services import game_service
from tests.helpers import auth, create_third_player, create_user, make_room, start_new_game


def run_threads(funcs, timeout=30):
    barrier = threading.Barrier(len(funcs))
    results = [None] * len(funcs)

    def runner(i, fn):
        try:
            barrier.wait(timeout=15)
            results[i] = fn()
        except Exception as exc:  # noqa: BLE001
            results[i] = exc

    threads = [
        threading.Thread(target=runner, args=(i, fn), daemon=True)
        for i, fn in enumerate(funcs)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout)
    return results


def http_submit(app, token, game_id, content, request_id):
    with app.test_client() as c:
        resp = c.post(
            f"/api/games/{game_id}/submit",
            json={"content": content, "request_id": request_id},
            headers=auth(token),
        )
        return resp.status_code, resp.get_json()


def http_resign(app, token, game_id, request_id):
    with app.test_client() as c:
        resp = c.post(
            f"/api/games/{game_id}/resign",
            json={"request_id": request_id},
            headers=auth(token),
        )
        return resp.status_code, resp.get_json()


def http_detail(app, token, game_id):
    with app.test_client() as c:
        resp = c.get(f"/api/games/{game_id}", headers=auth(token))
        return resp.status_code, resp.get_json()


def http_join(app, token, room_id):
    with app.test_client() as c:
        resp = c.post(f"/api/rooms/{room_id}/join", headers=auth(token))
        return resp.status_code, resp.get_json()


def http_start(app, token, room_id):
    with app.test_client() as c:
        resp = c.post(f"/api/rooms/{room_id}/start", headers=auth(token))
        return resp.status_code, resp.get_json()


def sweep_in_thread(app, now):
    with app.app_context():
        try:
            return game_service.sweep_expired(now)
        finally:
            db.session.remove()


def test_same_turn_concurrent_double_submit(env):
    """同一回合当前玩家并发提交两条不同诗句（不同 request_id）：只有一条成功。"""
    app, client = env["app"], env["client"]
    g = start_new_game(client, env["players"])
    first = g["first"]
    db.session.remove()
    results = run_threads([
        (lambda: http_submit(app, first["token"], g["game_id"], "举头望明月", "cc-double-1")),
        (lambda: http_submit(app, first["token"], g["game_id"], "明月松间照", "cc-double-2")),
    ])
    db.session.remove()
    assert all(isinstance(r, tuple) for r in results), results
    oks = [r for r in results if r[0] == 200 and r[1]["data"].get("valid") is True]
    errors = [r for r in results if r[1]["code"] == 3004]
    assert len(oks) == 1
    assert len(errors) == 1
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 1
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.turn_number == 2
    assert db_game.current_player_id == g["second"]["id"]
    assert db_game.status == "PLAYING"


def test_both_players_concurrent_submit(env):
    """双方同时提交有效诗句：每回合至多成功一次，状态始终一致（无丢失更新）。"""
    app, client = env["app"], env["client"]
    for i in range(3):
        g = start_new_game(client, env["players"], room_name=f"双方并发{i}")
        first, second = g["first"], g["second"]
        db.session.remove()
        results = run_threads([
            (lambda i=i, g=g, first=first: http_submit(
                app, first["token"], g["game_id"], "举头望明月", f"both-a-{i}")),
            (lambda i=i, g=g, second=second: http_submit(
                app, second["token"], g["game_id"], "明月松间照", f"both-b-{i}")),
        ])
        db.session.remove()
        assert all(isinstance(r, tuple) for r in results), results
        oks = [r for r in results if r[0] == 200 and r[1]["data"].get("valid") is True]
        errors = [r for r in results if r[1]["code"] == 3004]
        assert len(oks) + len(errors) == 2
        moves = (
            db.session.query(GameMove)
            .filter_by(game_id=g["game_id"], is_valid=True)
            .order_by(GameMove.id).all()
        )
        assert len(moves) == len(oks) and len(moves) in (1, 2)
        if len(moves) == 1:
            assert moves[0].player_id == first["id"]
        else:
            assert [m.player_id for m in moves] == [first["id"], second["id"]]
        db_game = db.session.get(Game, g["game_id"])
        assert db_game.turn_number == 1 + len(moves)
        assert db_game.current_player_id == (first["id"] if len(moves) == 2 else second["id"])


def test_timeout_and_submit_race(env, events):
    """超时与提交竞争：提交必被拒绝，单次 TIMEOUT 结算。"""
    app, client, clock = env["app"], env["client"], env["clock"]
    for i in range(3):
        g = start_new_game(client, env["players"], timeout_seconds=30, room_name=f"超时提交竞争{i}")
        first = g["first"]
        clock.advance(31)
        before = len(events)
        db.session.remove()
        results = run_threads([
            (lambda i=i, g=g, first=first: http_submit(
                app, first["token"], g["game_id"], "举头望明月", f"race-ts-sub-{i}")),
            (lambda g=g, second=g["second"]: http_detail(app, second["token"], g["game_id"])),
            (lambda: sweep_in_thread(app, clock.current)),
        ])
        db.session.remove()
        assert all(not isinstance(r, Exception) for r in results), results
        new_events = events[before:]
        names = [e[0] for e in new_events]
        assert names.count("game_finished") == 1, names
        assert names.count("game_timeout") == 1, names
        db_game = db.session.get(Game, g["game_id"])
        assert db_game.status == "FINISHED"
        assert db_game.end_reason == "TIMEOUT"
        assert db_game.loser_id == first["id"]
        assert db_game.winner_id == g["second"]["id"]
        assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 0
        assert db.session.query(Mistake).filter_by(game_id=g["game_id"]).count() == 0
        status, body = results[0]
        assert isinstance(status, int)
        if body["code"] == 0:
            assert body["data"]["valid"] is False
            assert body["data"]["error_type"] == "TIMEOUT"
        else:
            assert body["code"] == 3003


def test_resign_and_submit_race(env, events):
    """放弃与提交竞争：两种串行结果都合法，但绝无双结算/状态错乱。"""
    app, client = env["app"], env["client"]
    for i in range(5):
        g = start_new_game(client, env["players"], room_name=f"放弃提交竞争{i}")
        first, second = g["first"], g["second"]
        before = len(events)
        db.session.remove()
        results = run_threads([
            (lambda i=i, g=g, first=first: http_submit(
                app, first["token"], g["game_id"], "举头望明月", f"race-rs-sub-{i}")),
            (lambda i=i, g=g, first=first: http_resign(
                app, first["token"], g["game_id"], f"race-rs-res-{i}")),
        ])
        db.session.remove()
        assert all(isinstance(r, tuple) for r in results), results
        new_events = events[before:]
        finished = [e for e in new_events if e[0] == "game_finished"]
        db_game = db.session.get(Game, g["game_id"])
        valid_moves = db.session.query(GameMove).filter_by(
            game_id=g["game_id"], is_valid=True).count()
        assert len(finished) <= 1
        if db_game.status == "FINISHED":
            # 放弃先到：提交被拒，无有效行动
            assert db_game.end_reason == "RESIGNED"
            assert db_game.loser_id == first["id"]
            assert db_game.winner_id == second["id"]
            assert len(finished) == 1
            assert valid_moves == 0
        else:
            # 提交先到成功；放弃时已轮到对手 → 放弃被拒（NOT_YOUR_TURN）
            assert db_game.status == "PLAYING"
            assert len(finished) == 0
            assert valid_moves == 1
            assert db_game.turn_number == 2
            assert db_game.current_player_id == second["id"]
            resign_result = results[1]
            assert resign_result[1]["code"] == 3004


def test_timeout_and_resign_race(env, events):
    app, client, clock = env["app"], env["client"], env["clock"]
    g = start_new_game(client, env["players"], timeout_seconds=30, room_name="超时放弃竞争")
    first = g["first"]
    clock.advance(31)
    before = len(events)
    db.session.remove()
    results = run_threads([
        (lambda: http_resign(app, first["token"], g["game_id"], "race-tr-res")),
        (lambda: sweep_in_thread(app, clock.current)),
        (lambda: http_detail(app, g["second"]["token"], g["game_id"])),
    ])
    db.session.remove()
    assert all(not isinstance(r, Exception) for r in results), results
    names = [e[0] for e in events[before:]]
    assert names.count("game_finished") == 1
    assert names.count("game_timeout") == 1
    assert names.count("player_resigned") == 0
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED"
    assert db_game.end_reason == "TIMEOUT"
    assert db_game.loser_id == first["id"]
    status, body = results[0]
    assert status == 409 and body["code"] == 3003


def test_concurrent_duplicate_resign_requests(env, events):
    """重复结束请求同时到达：只结算一次，两个请求都得到幂等结果。"""
    app, client = env["app"], env["client"]
    g = start_new_game(client, env["players"])
    first, second = g["first"], g["second"]
    before = len(events)
    db.session.remove()
    results = run_threads([
        (lambda: http_resign(app, first["token"], g["game_id"], "dup-end-1")),
        (lambda: http_resign(app, first["token"], g["game_id"], "dup-end-2")),
    ])
    db.session.remove()
    assert all(isinstance(r, tuple) for r in results), results
    for status, body in results:
        assert status == 200 and body["code"] == 0
        assert body["data"]["resigned"] is True
        assert body["data"]["game"]["end_reason"] == "RESIGNED"
        assert body["data"]["game"]["winner_id"] == second["id"]
    names = [e[0] for e in events[before:]]
    assert names.count("game_finished") == 1
    assert names.count("player_resigned") == 1
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.status == "FINISHED" and db_game.loser_id == first["id"]


def test_concurrent_retry_same_request_id_submit(env):
    """同一 request_id 的网络重试同时到达：返回同一结果，只写一条行动与幂等记录。"""
    app, client = env["app"], env["client"]
    g = start_new_game(client, env["players"])
    first = g["first"]
    db.session.remove()
    results = run_threads([
        (lambda: http_submit(app, first["token"], g["game_id"], "举头望明月", "same-req-id")),
        (lambda: http_submit(app, first["token"], g["game_id"], "举头望明月", "same-req-id")),
    ])
    db.session.remove()
    assert all(isinstance(r, tuple) for r in results), results
    assert results[0][1] == results[1][1]
    assert results[0][1]["code"] == 0 and results[0][1]["data"]["valid"] is True
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 1
    assert db.session.query(IdempotencyRecord).count() == 1
    db_game = db.session.get(Game, g["game_id"])
    assert db_game.turn_number == 2


def test_concurrent_room_join_last_slot(env):
    app, client = env["app"], env["client"]
    host = env["players"]["host"]
    carol = create_third_player(client)
    dave_id, dave_token = create_user(client, "dave")
    dave = {"id": dave_id, "token": dave_token, "username": "dave"}
    room = make_room(client, host["token"])
    db.session.remove()
    results = run_threads([
        (lambda: http_join(app, carol["token"], room["id"])),
        (lambda: http_join(app, dave["token"], room["id"])),
    ])
    db.session.remove()
    assert all(isinstance(r, tuple) for r in results), results
    successes = [r for r in results if r[1]["code"] == 0]
    fulls = [r for r in results if r[1]["code"] == 2002]
    assert len(successes) == 1 and len(fulls) == 1
    detail = client.get(f"/api/rooms/{room['id']}", headers=auth(host["token"])).get_json()["data"]
    assert detail["player_count"] == 2


def test_concurrent_double_start_same_room(env):
    app, client = env["app"], env["client"]
    host, guest = env["players"]["host"], env["players"]["guest"]
    room = make_room(client, host["token"])
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(guest["token"]))
    db.session.remove()
    results = run_threads([
        (lambda: http_start(app, host["token"], room["id"])),
        (lambda: http_start(app, host["token"], room["id"])),
    ])
    db.session.remove()
    assert all(isinstance(r, tuple) for r in results), results
    for status, body in results:
        assert status == 200 and body["code"] == 0
    game_ids = {body["data"]["game_id"] for _status, body in results}
    assert len(game_ids) == 1
    assert db.session.query(Game).filter_by(room_id=room["id"]).count() == 1
