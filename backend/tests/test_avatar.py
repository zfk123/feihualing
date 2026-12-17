"""用户自定义头像：上传、替换、读取、恢复自动生成默认头像与校验。"""
import io
from pathlib import Path

from tests.helpers import auth

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x11" * 32


def _upload(client, token, data, filename="avatar.png", field="avatar"):
    return client.post(
        "/api/users/avatar",
        data={field: (io.BytesIO(data), filename)},
        content_type="multipart/form-data",
        headers=auth(token),
    )


def _avatar_path(app, url):
    filename = url.rsplit("/", 1)[-1]
    return Path(app.config["AVATAR_UPLOAD_DIR"]) / filename


def test_avatar_upload_profile_serving_and_public_payloads(env):
    app, client = env["app"], env["client"]
    alice, bob = env["players"]["host"], env["players"]["guest"]

    # 默认无自定义头像（前端按用户名自动生成默认头像）
    prof = client.get("/api/users/profile", headers=auth(alice["token"])).get_json()["data"]
    assert prof["avatar_url"] is None
    me = client.get("/api/auth/me", headers=auth(alice["token"])).get_json()["data"]
    assert me["avatar_url"] is None
    login_data = client.post("/api/auth/login", json={
        "username": "alice", "password": "passw0rd123"}).get_json()["data"]
    assert login_data["user"]["avatar_url"] is None

    # 上传 PNG 头像
    resp = _upload(client, alice["token"], PNG_BYTES)
    body = resp.get_json()
    assert resp.status_code == 200 and body["code"] == 0, body
    data = body["data"]
    url = data["avatar_url"]
    assert url.startswith("/api/users/avatars/")
    assert url.endswith(".png")
    file_path = _avatar_path(app, url)
    assert file_path.is_file() and file_path.read_bytes() == PNG_BYTES

    # 个人资料 / me / 登录响应均带同一头像地址
    prof = client.get("/api/users/profile", headers=auth(alice["token"])).get_json()["data"]
    assert prof["avatar_url"] == url
    me = client.get("/api/auth/me", headers=auth(alice["token"])).get_json()["data"]
    assert me["avatar_url"] == url
    login_data = client.post("/api/auth/login", json={
        "username": "alice", "password": "passw0rd123"}).get_json()["data"]
    assert login_data["user"]["avatar_url"] == url

    # 头像文件公开可读取（<img> 直接加载，无需 Authorization）
    raw = client.get(url)
    assert raw.status_code == 200
    assert raw.data == PNG_BYTES
    assert raw.mimetype == "image/png"

    # 房间、大厅、对局、历史记录等公开用户信息均携带 avatar_url
    room = client.post("/api/rooms", json={"room_name": "头像测试局", "keyword_mode": "RANDOM"},
                       headers=auth(alice["token"])).get_json()["data"]
    assert room["host"]["avatar_url"] == url
    assert room["players"][0]["avatar_url"] == url
    lobby = client.get("/api/rooms", headers=auth(bob["token"])).get_json()["data"]
    target = next(i for i in lobby["items"] if i["id"] == room["id"])
    assert target["host"]["avatar_url"] == url
    client.post(f"/api/rooms/{room['id']}/join", headers=auth(bob["token"]))
    started = client.post(f"/api/rooms/{room['id']}/start",
                          headers=auth(alice["token"])).get_json()["data"]
    game = started["game"]
    by_id = {game["player1"]["id"]: game["player1"], game["player2"]["id"]: game["player2"]}
    assert by_id[alice["id"]]["avatar_url"] == url
    assert by_id[bob["id"]]["avatar_url"] is None
    game_detail = client.get(f"/api/games/{game['id']}", headers=auth(bob["token"])).get_json()["data"]
    assert game_detail["player1"]["avatar_url"] == (url if game_detail["player1"]["id"] == alice["id"] else None)
    assert game_detail["player2"]["avatar_url"] == (url if game_detail["player2"]["id"] == alice["id"] else None)

    # 其他用户不受影响：bob 仍为默认头像，bob 恢复默认不会动 alice 文件
    bob_prof = client.get("/api/users/profile", headers=auth(bob["token"])).get_json()["data"]
    assert bob_prof["avatar_url"] is None
    assert client.delete("/api/users/avatar", headers=auth(bob["token"])).get_json()["data"]["avatar_url"] is None
    assert file_path.is_file()
    assert client.get(url).status_code == 200


def test_avatar_replace_and_reset_to_default(env):
    app, client = env["app"], env["client"]
    token = env["players"]["host"]["token"]

    first = _upload(client, token, PNG_BYTES).get_json()["data"]
    old_url = first["avatar_url"]
    old_path = _avatar_path(app, old_url)
    assert old_path.is_file()

    # 再次上传（字段名 file 兼容）：更新头像并删除旧文件
    second = _upload(client, token, JPEG_BYTES, filename="new.jpg", field="file").get_json()["data"]
    new_url = second["avatar_url"]
    assert new_url != old_url and new_url.endswith(".jpg")
    new_path = _avatar_path(app, new_url)
    assert new_path.is_file() and new_path.read_bytes() == JPEG_BYTES
    assert not old_path.exists()
    assert client.get(old_url).status_code == 404
    assert client.get(new_url).mimetype == "image/jpeg"

    # 恢复自动生成的默认头像：清空 avatar_url 并删除文件
    resp = client.delete("/api/users/avatar", headers=auth(token))
    body = resp.get_json()
    assert resp.status_code == 200 and body["code"] == 0
    assert body["data"]["avatar_url"] is None
    assert not new_path.exists()
    assert client.get(new_url).status_code == 404
    prof = client.get("/api/users/profile", headers=auth(token)).get_json()["data"]
    assert prof["avatar_url"] is None
    me = client.get("/api/auth/me", headers=auth(token)).get_json()["data"]
    assert me["avatar_url"] is None
    # 重复恢复默认幂等
    again = client.delete("/api/users/avatar", headers=auth(token)).get_json()
    assert again["code"] == 0 and again["data"]["avatar_url"] is None


def test_avatar_validation_and_auth(env, monkeypatch):
    app, client = env["app"], env["client"]
    token = env["players"]["host"]["token"]

    # 未登录
    assert client.post("/api/users/avatar").status_code == 401
    assert client.delete("/api/users/avatar").status_code == 401
    # 未选择文件
    resp = client.post("/api/users/avatar", headers=auth(token))
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    # 空文件
    resp = _upload(client, token, b"")
    assert resp.status_code == 400 and resp.get_json()["code"] == 1000
    # 非图片
    resp = _upload(client, token, b"not an image at all", filename="a.png")
    assert resp.status_code == 400
    assert resp.get_json()["code"] == 1000 and "仅支持" in resp.get_json()["message"]
    # 超过大小上限
    monkeypatch.setitem(app.config, "AVATAR_MAX_BYTES", 16)
    resp = _upload(client, token, PNG_BYTES)
    assert resp.status_code == 400
    assert resp.get_json()["code"] == 1000 and ("不能超过" in resp.get_json()["message"] or "过大" in resp.get_json()["message"])
    # 失败上传不产生头像记录
    prof = client.get("/api/users/profile", headers=auth(token)).get_json()["data"]
    assert prof["avatar_url"] is None
    # 不存在的头像文件 / 非法文件名
    assert client.get("/api/users/avatars/not-exist.png").status_code == 404
    assert client.get("/api/users/avatars/bad!name.png").status_code == 404
