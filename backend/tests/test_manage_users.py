"""用户管理脚本（scripts/manage_users.py）测试：添加/查询/改密/删除与向导交互。"""
import pytest
from werkzeug.security import check_password_hash

from app.errors.exceptions import APIError
from app.extensions import db
from app.models import Game, GameMove, GamePlayer, GameRoom, Mistake, Poem, User
from scripts import manage_users as mu
from tests.helpers import auth, make_room, start_new_game, submit


def test_manage_users_create_list_password_and_delete(env):
    client = env["client"]

    # 校验规则与注册一致：非法用户名 / 重复用户名 / 弱密码
    with pytest.raises(APIError):
        mu.create_user("x", "passw0rd123")
    with pytest.raises(APIError):
        mu.create_user("alice", "passw0rd123")
    with pytest.raises(APIError):
        mu.create_user("valid_name", "short")

    user = mu.create_user("managed_user", "passw0rd123")
    assert user.id and user.is_bot is False and user.is_active is True
    assert check_password_hash(user.password_hash, "passw0rd123")

    # 登录接口验证哈希密码可用
    resp = client.post("/api/auth/login", json={
        "username": "managed_user", "password": "passw0rd123"})
    body = resp.get_json()
    assert body["code"] == 0
    old_token = body["data"]["token"]

    # 查询与列表展示
    users = mu.query_users()
    assert any(u.username == "managed_user" for u in users)
    rendered = mu.render_user_list(users)
    assert "managed_user" in rendered and "普通" in rendered and "正常" in rendered
    assert mu.find_user("managed_user").id == user.id
    assert mu.find_user(str(user.id)).username == "managed_user"
    assert mu.find_user("no_such_user") is None
    assert "暂无用户" in mu.render_user_list([])

    # 修改密码：递增 token_version 使旧 token 失效，新密码可登录
    old_version = user.token_version
    mu.update_user_password(user, "newPass456")
    assert user.token_version == old_version + 1
    db.session.expire_all()
    assert check_password_hash(db.session.get(User, user.id).password_hash, "newPass456")
    assert client.get("/api/auth/me", headers=auth(old_token)).status_code == 401
    assert client.post("/api/auth/login", json={
        "username": "managed_user", "password": "newPass456"}).get_json()["code"] == 0

    # 删除新用户（无关联数据）
    old_id = user.id
    result = mu.delete_user_account(db.session.get(User, old_id))
    assert result["username"] == "managed_user"
    assert result["games"] == 0 and result["poems"] == 0
    db.session.expire_all()
    assert db.session.get(User, old_id) is None


def test_delete_user_cascades_related_data_and_keeps_poems(env):
    client = env["client"]
    alice, bob = env["players"]["host"], env["players"]["guest"]

    # alice 投稿一首诗
    created = client.post("/api/poems", json={
        "title": "删除用户测试诗", "author": "alice", "dynasty": "唐", "genre": "诗",
        "content": "明月照新亭，清风入我怀。",
    }, headers=auth(alice["token"])).get_json()
    assert created["code"] == 0
    poem_id = created["data"]["id"]

    # alice 参与对局并产生错题
    g = start_new_game(client, env["players"], custom_keyword="月", room_name="删除用户对局")
    first = g["first"]
    if first["id"] != alice["id"]:
        assert submit(client, first["token"], g["game_id"], "举头望明月").get_json()["data"]["valid"] is True
    body = submit(client, alice["token"], g["game_id"], "根本不存在的测试诗句").get_json()
    assert body["data"]["valid"] is False

    # alice 作为房主的等待房间（bob 已加入）
    room = make_room(client, alice["token"], room_name="删除用户房间")
    assert client.post(f"/api/rooms/{room['id']}/join", headers=auth(bob["token"])).get_json()["code"] == 0

    db.session.expire_all()
    counts = mu.get_user_related_counts(alice["id"])
    assert counts["games"] >= 1
    assert counts["moves"] >= 1
    assert counts["mistakes"] >= 1
    # 上一局结束后的房间保留用于“再来一局”，加上新建等待房间共 2 间
    assert counts["rooms"] == 2 and counts["room_members"] >= 4
    assert counts["poems"] == 1

    alice_obj = db.session.get(User, alice["id"])
    result = mu.delete_user_account(alice_obj)
    assert result["username"] == "alice"
    assert result["games"] == counts["games"] and result["poems"] == 1

    db.session.expire_all()
    assert db.session.get(User, alice["id"]) is None
    assert db.session.get(Game, g["game_id"]) is None
    assert db.session.query(GameMove).filter_by(game_id=g["game_id"]).count() == 0
    assert db.session.query(Mistake).filter_by(user_id=alice["id"]).count() == 0
    assert db.session.get(GameRoom, room["id"]) is None
    assert db.session.query(GamePlayer).filter_by(room_id=room["id"]).count() == 0
    # 其他用户保留
    assert db.session.get(User, bob["id"]) is not None
    assert client.get("/api/auth/me", headers=auth(bob["token"])).status_code == 200
    # 用户投稿诗词保留在题库，归属解除
    poem = db.session.get(Poem, poem_id)
    assert poem is not None and poem.created_by_id is None
    detail = client.get(f"/api/poems/{poem_id}", headers=auth(bob["token"])).get_json()
    assert detail["code"] == 0 and detail["data"]["can_manage"] is False


def test_wizard_interactive_flow(env, capsys):
    app = env["app"]
    inputs = iter([
        "2", "wizard_user",       # 添加用户
        "1",                      # 查询列表
        "4", "wizard_user",       # 修改密码
        "3", "wizard_user", "y",  # 删除用户并确认
        "9",                      # 无效菜单项
        "0",                      # 退出
    ])
    passwords = iter([
        "passw0rd123", "passw0rd123",  # 添加时密码 + 确认
        "newPass456", "newPass456",    # 改密时新密码 + 确认
    ])
    mu.run_wizard(
        app,
        input_func=lambda _prompt: next(inputs),
        password_func=lambda _prompt: next(passwords),
    )
    out = capsys.readouterr().out
    assert "添加成功" in out and "wizard_user" in out
    assert "密码已修改" in out
    assert "已删除" in out
    assert "无效选择" in out
    assert "已退出" in out
    db.session.expire_all()
    assert db.session.query(User).filter_by(username="wizard_user").first() is None


def test_wizard_delete_cancel_and_not_found(env, capsys):
    app = env["app"]
    inputs = iter([
        "3", "alice", "n",   # 取消删除
        "4", "ghost_user",   # 不存在用户改密
        "3", "ghost_user",   # 不存在用户删除
        "0",
    ])
    mu.run_wizard(app, input_func=lambda _prompt: next(inputs), password_func=None)
    out = capsys.readouterr().out
    assert "已取消" in out
    assert out.count("未找到用户") == 2
    # alice 未被删除
    db.session.expire_all()
    assert db.session.query(User).filter_by(username="alice").first() is not None
