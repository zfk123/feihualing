from datetime import timedelta

from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import User
from tests.helpers import DEFAULT_PASSWORD, auth, login, register


def test_register_success(client):
    resp = register(client, "飞花玩家A")
    body = resp.get_json()
    assert resp.status_code == 200
    assert body["code"] == 0
    user = body["data"]["user"]
    assert user["username"] == "飞花玩家A"
    assert "password" not in user and "password_hash" not in user

    db_user = db.session.get(User, user["id"])
    assert db_user.password_hash != DEFAULT_PASSWORD
    assert DEFAULT_PASSWORD not in db_user.password_hash


def test_register_duplicate_username(client):
    assert register(client, "alice").get_json()["code"] == 0
    resp = register(client, "alice")
    assert resp.status_code == 409
    assert resp.get_json()["code"] == 1101


def test_register_validation(client):
    # 用户名为空
    r = client.post("/api/auth/register", json={"username": "  ", "password": "abc12345", "confirm_password": "abc12345"})
    assert r.status_code == 400 and r.get_json()["code"] == 1000
    # 用户名过短
    r = register(client, "a")
    assert r.status_code == 400 and r.get_json()["code"] == 1000
    # 用户名过长
    r = register(client, "a" * 31)
    assert r.get_json()["code"] == 1000
    # 非法字符
    r = register(client, "bad name!")
    assert r.get_json()["code"] == 1000
    # 密码过短
    r = client.post("/api/auth/register", json={"username": "bob", "password": "a1", "confirm_password": "a1"})
    assert r.get_json()["code"] == 1000
    # 密码不含数字
    r = client.post("/api/auth/register", json={"username": "bob", "password": "abcdefgh", "confirm_password": "abcdefgh"})
    assert r.get_json()["code"] == 1000
    # 两次密码不一致
    r = client.post("/api/auth/register", json={"username": "bob", "password": "abc12345", "confirm_password": "abc12346"})
    assert r.get_json()["code"] == 1000
    # 以上均未创建用户
    assert db.session.query(User).count() == 0


def test_login_success_and_me(client):
    register(client, "alice")
    token = login(client, "alice")
    assert token
    resp = client.get("/api/auth/me", headers=auth(token))
    body = resp.get_json()
    assert body["code"] == 0
    assert body["data"]["username"] == "alice"


def test_login_wrong_password(client):
    register(client, "alice")
    resp = client.post("/api/auth/login", json={"username": "alice", "password": "wrong-pass-1"})
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1102


def test_login_unknown_user(client):
    resp = client.post("/api/auth/login", json={"username": "nobody", "password": "abc12345"})
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1102


def test_me_requires_token(client):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1001
    resp = client.get("/api/auth/me", headers=auth("not-a-real-token"))
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1001


def test_expired_token_rejected(client, app):
    register(client, "alice")
    token = login(client, "alice")
    me = client.get("/api/auth/me", headers=auth(token)).get_json()
    uid = me["data"]["id"]
    expired = create_access_token(
        identity=str(uid), additional_claims={"ver": 1},
        expires_delta=timedelta(seconds=-10),
    )
    resp = client.get("/api/auth/me", headers=auth(expired))
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1001


def test_logout_revokes_token(client):
    register(client, "alice")
    token = login(client, "alice")
    assert client.get("/api/auth/me", headers=auth(token)).get_json()["code"] == 0
    resp = client.post("/api/auth/logout", headers=auth(token))
    assert resp.get_json()["code"] == 0
    # 已吊销
    resp = client.get("/api/auth/me", headers=auth(token))
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1001
    # 未登录不能登出
    assert client.post("/api/auth/logout").status_code == 401


def test_change_password(client):
    register(client, "alice")
    token = login(client, "alice")
    # 原密码错误
    r = client.post("/api/auth/change-password", headers=auth(token), json={
        "old_password": "wrong-pass-1", "new_password": "newpass123", "confirm_password": "newpass123"})
    assert r.status_code == 400 and r.get_json()["code"] == 1104
    # 新密码不符合规则
    r = client.post("/api/auth/change-password", headers=auth(token), json={
        "old_password": DEFAULT_PASSWORD, "new_password": "short", "confirm_password": "short"})
    assert r.status_code == 400 and r.get_json()["code"] == 1000
    # 两次不一致
    r = client.post("/api/auth/change-password", headers=auth(token), json={
        "old_password": DEFAULT_PASSWORD, "new_password": "newpass123", "confirm_password": "newpass124"})
    assert r.status_code == 400 and r.get_json()["code"] == 1000
    # 成功修改
    r = client.post("/api/auth/change-password", headers=auth(token), json={
        "old_password": DEFAULT_PASSWORD, "new_password": "newpass123", "confirm_password": "newpass123"})
    assert r.get_json()["code"] == 0
    # 旧 token 失效（token_version 不匹配）
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401
    # 旧密码不能登录
    r = client.post("/api/auth/login", json={"username": "alice", "password": DEFAULT_PASSWORD})
    assert r.status_code == 401
    # 新密码可以登录
    new_token = login(client, "alice", "newpass123")
    assert client.get("/api/auth/me", headers=auth(new_token)).get_json()["code"] == 0
