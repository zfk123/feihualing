"""新功能浏览器端到端验证（无头 Edge + CDP）：真实前端 + 真实后端 + 真实诗词数据。

用法（需先启动服务，如运行根目录 start.bat）：
    python tests/ui_e2e_new_features.py [--app http://127.0.0.1:5173] [--api http://127.0.0.1:5000]

覆盖：
A. 双标签页独立账号（sessionStorage 隔离）+ 「开始游戏」修复验证
B. 人机对战：主页入口 → 与创建房间同页面 → 自动邀请机器人入座（随机风雅昵称）
   → 用户点击开始游戏 → 机器人自动接诗（真实调度 1.5~4s，自定义令字模式）→ 放弃结算 → 历史显示机器人
C. 「开始游戏」人数不足提示；单人离开 → 房间自动解散并从数据库删除（大厅不再展示）；房主离开移交
D. 自定义令字合法性校验：非法令字前端提示不允许创建；后端同样拒绝（2007）
E. 添加诗词到题库：主页入口 → 表单（按诗词表字段）→ 我的诗词管理（修改/删除）
   → 诗词库检索标记「我的投稿」→ 真实对局中提交新增诗句有效且机器人自动应战
F. 错题本清空（二次确认后清空本人全部错题）；个人中心上传自定义头像（顶栏/个人中心同步显示），
   并可一键恢复按用户名自动生成的默认头像（旧头像文件清理）
"""
import argparse
import base64
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid
import zlib
from pathlib import Path

import requests
import websocket

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]
SHOT_DIR = Path(__file__).resolve().parents[1] / "data" / "screenshots"
DEBUG_PORT = 9223
RESIGN_CONFIRM_TEXT = "确定要放弃本局游戏吗？放弃后将立即判负，对手获胜，且无法撤销。"


class Tab:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=60)
        self.msg_id = 0
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("DOM.enable")
        self.send("Page.addScriptToEvaluateOnNewDocument", {
            "source": (
                "window.__capturedErrors = [];"
                "window.addEventListener('error', e => window.__capturedErrors.push(String(e.message || e.error)));"
                "window.addEventListener('unhandledrejection', e => window.__capturedErrors.push('unhandledrejection: ' + String(e.reason)));"
            )
        })

    def send(self, method, params=None):
        self.msg_id += 1
        mid = self.msg_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} 失败: {msg['error']}")
                return msg.get("result", {})

    def navigate(self, url):
        self.send("Page.navigate", {"url": url})
        time.sleep(0.8)

    def eval(self, expression):
        res = self.send("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True,
        })
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS 异常: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def wait_js(self, expression, timeout=12.0, desc=None):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.eval(expression):
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.25)
        raise AssertionError(f"等待超时: {desc or expression}")

    def wait_text(self, text, timeout=12.0):
        return self.wait_js(f"document.body.innerText.includes({json.dumps(text)})",
                            timeout, f"页面文本: {text}")

    def wait_path_re(self, pattern, timeout=12.0):
        return self.wait_js(f"/{pattern}/.test(location.pathname)", timeout, f"路径匹配: {pattern}")

    def screenshot(self, name):
        SHOT_DIR.mkdir(parents=True, exist_ok=True)
        data = self.send("Page.captureScreenshot", {"format": "png"})["data"]
        path = SHOT_DIR / name
        path.write_bytes(base64.b64decode(data))
        print(f"   截图: {path.name}")
        return path

    def set_input_by_placeholder(self, placeholder_part, value):
        ok = self.eval(
            "(() => { const el = [...document.querySelectorAll('input')].find(el => (el.getAttribute('placeholder') || '').includes(%s));"
            " if (!el) return false;"
            " const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
            " setter.call(el, %s);"
            " el.dispatchEvent(new Event('input', {bubbles: true}));"
            " el.dispatchEvent(new Event('change', {bubbles: true}));"
            " return true; })()" % (json.dumps(placeholder_part), json.dumps(value))
        )
        if not ok:
            raise AssertionError(f"找不到输入框: {placeholder_part}")

    def click_button(self, text, scope="document"):
        ok = self.eval(
            "(() => { const btn = [...%s.querySelectorAll('button')].find(b => (b.innerText || '').replace(/\\s+/g, '').includes(%s));"
            " if (!btn) return false; btn.click(); return true; })()" % (scope, json.dumps(text.replace(" ", "")))
        )
        if not ok:
            raise AssertionError(f"找不到按钮: {text}")

    def set_file_input(self, selector, file_path):
        doc = self.send("DOM.getDocument", {"depth": -1})
        node = self.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": selector})
        if not node.get("nodeId"):
            raise AssertionError(f"找不到文件输入框: {selector}")
        self.send("DOM.setFileInputFiles", {"nodeId": node["nodeId"], "files": [str(file_path)]})

    def errors(self):
        try:
            return self.eval("window.__capturedErrors || []") or []
        except Exception:  # noqa: BLE001
            return []

    def close(self):
        try:
            self.ws.close()
        except Exception:  # noqa: BLE001
            pass


class EdgeApp:
    def __init__(self):
        exe = next((p for p in EDGE_CANDIDATES if Path(p).exists()), None)
        if not exe:
            raise RuntimeError("未找到 Edge/Chrome 可执行文件")
        self.profile_dir = tempfile.mkdtemp(prefix="fhl-edge-new-")
        self.proc = subprocess.Popen(
            [
                exe, "--headless=new", f"--remote-debugging-port={DEBUG_PORT}",
                f"--user-data-dir={self.profile_dir}", "--window-size=1440,960",
                "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                "--lang=zh-CN", "about:blank",
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.base = f"http://127.0.0.1:{DEBUG_PORT}"
        for _ in range(60):
            try:
                requests.get(self.base + "/json/version", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.25)
        else:
            raise RuntimeError("Edge 调试端口未就绪")

    def new_tab(self):
        tab = requests.put(self.base + "/json/new?about:blank", timeout=5).json()
        return Tab(tab["webSocketDebuggerUrl"])

    def close(self):
        try:
            self.proc.terminate()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(self.profile_dir, ignore_errors=True)


class Api:
    def __init__(self, base, token):
        self.base = base.rstrip("/")
        self.s = requests.Session()
        self.s.headers["Authorization"] = f"Bearer {token}"

    def _ok(self, resp):
        assert resp.status_code == 200, resp.text[:300]
        body = resp.json()
        assert body["code"] == 0, body
        return body["data"]

    def post(self, path, payload=None):
        return self._ok(self.s.post(self.base + path, json=payload or {}, timeout=20))

    def get(self, path, params=None):
        return self._ok(self.s.get(self.base + path, params=params or {}, timeout=20))


def register(tab, app_url, username, password="uiPass12345"):
    tab.navigate(app_url + "/register")
    tab.wait_text("注册账号")
    tab.set_input_by_placeholder("中文、英文、数字或下划线", username)
    tab.set_input_by_placeholder("至少 8 位", password)
    tab.set_input_by_placeholder("请再次输入密码", password)
    tab.click_button("注册")
    tab.wait_js("location.pathname === '/'")
    tab.wait_text(username)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", default="http://127.0.0.1:5173")
    parser.add_argument("--api", default="http://127.0.0.1:5000")
    args = parser.parse_args()
    app_url, api_url = args.app.rstrip("/"), args.api.rstrip("/")
    stamp = str(int(time.time()))[-6:]
    name_a, name_b = f"fix_a_{stamp}", f"fix_b_{stamp}"

    edge = EdgeApp()
    all_errors = []
    try:
        tab_a = edge.new_tab()
        tab_b = edge.new_tab()

        print("A) 双标签页独立登录（sessionStorage 隔离）+ 开始游戏修复")
        register(tab_a, app_url, name_a)
        token_a = tab_a.eval("sessionStorage.getItem('fhl_token')")
        user_a = tab_a.eval("JSON.parse(sessionStorage.getItem('fhl_user'))")
        register(tab_b, app_url, name_b)
        token_b = tab_b.eval("sessionStorage.getItem('fhl_token')")
        user_b = tab_b.eval("JSON.parse(sessionStorage.getItem('fhl_user'))")
        assert token_a and token_b and token_a != token_b
        # 标签 B 注册后，标签 A 的登录态不受影响（根因修复点）
        assert tab_a.eval("sessionStorage.getItem('fhl_token')") == token_a
        tab_a.navigate(app_url + "/")
        tab_a.wait_text(name_a)
        # 主页去重：移除「与人机对战」「进入大厅」按钮；卡片仅保留名称；导航栏去除个人中心，改由右上角头像+昵称进入
        card_titles = tab_a.eval("[...document.querySelectorAll('a.entry-card h3')].map(el => el.innerText.trim())")
        assert card_titles == ["人机对战", "创建房间", "添加诗词"], card_titles
        card_extra = tab_a.eval(
            "[...document.querySelectorAll('a.entry-card')].map(a => ({"
            " p: a.querySelectorAll('p').length, cta: a.querySelectorAll('.entry-cta').length,"
            " text: a.innerText.replace(/\\s+/g, '') }))"
        )
        assert all(x["p"] == 0 and x["cta"] == 0 for x in card_extra), card_extra
        assert [x["text"] for x in card_extra] == ["人机对战", "创建房间", "添加诗词"], card_extra
        nav_hrefs = tab_a.eval("[...document.querySelectorAll('nav.nav a')].map(a => a.getAttribute('href'))")
        assert nav_hrefs == ["/lobby", "/poems", "/mistakes", "/history"], nav_hrefs
        assert tab_a.eval("document.querySelector('.user-profile-link')?.getAttribute('href')") == "/profile"
        assert tab_a.eval(
            "(() => { const a = document.querySelector('.user-profile-link');"
            " return !!a && !!a.querySelector('.user-avatar')"
            " && a.querySelector('.username')?.innerText.trim() === %s })()"
            % json.dumps(name_a)
        ) is True
        assert tab_a.eval(
            "(() => { const img = document.querySelector('.brand img.brand-mark');"
            " return !!img && img.complete && img.naturalWidth > 0 })()"
        ) is True, "导航栏古风 logo 未加载"
        card_hrefs = tab_a.eval("[...document.querySelectorAll('a.entry-card')].map(a => a.getAttribute('href'))")
        assert not (set(nav_hrefs) & set(card_hrefs)), (nav_hrefs, card_hrefs)
        button_texts = tab_a.eval("[...document.querySelectorAll('button')].map(b => (b.innerText || '').trim())")
        assert not any(("与人机对战" in t or "进入大厅" in t) for t in button_texts), button_texts
        tab_a.screenshot("n00_home_layout.png")
        print("   主页布局：卡片仅保留名称，导航栏去除个人中心（右上角头像+昵称进入），新古风 logo 已显示")
        api_a = Api(api_url, token_a)
        api_b = Api(api_url, token_b)

        # 标签 A 创建房间
        tab_a.navigate(app_url + "/rooms/create")
        tab_a.wait_text("创建房间")
        tab_a.set_input_by_placeholder("2~30 个字符", f"双标签房间{stamp}")
        tab_a.click_button("创建房间")
        tab_a.wait_js(r"/^\/rooms\/\d+$/.test(location.pathname)")
        room_id = int(tab_a.eval("Number(location.pathname.split('/').pop())"))
        tab_a.wait_text("等待玩家加入")
        # 标签 B 的账号加入
        api_b.post(f"/api/rooms/{room_id}/join")
        tab_a.wait_text(name_b)
        tab_a.wait_text("2/2")
        # 标签 A 点击「开始游戏」→ 正常进入对战页（修复前会 403 无反应）
        tab_a.click_button("开始游戏")
        tab_a.wait_js(r"/^\/games\/\d+$/.test(location.pathname)", timeout=15)
        game_id = int(tab_a.eval("Number(location.pathname.split('/').pop())"))
        tab_a.wait_text("本局令字")
        tab_a.screenshot("n01_two_tabs_battle.png")
        print("   两标签页各自登录成功；房主点击开始游戏进入对战页（403 问题已修复）")
        # 结束该局：当前行动玩家（脚本侧 API）放弃 → 浏览器经 Socket 收到结束并跳转结果页
        detail = api_a.get(f"/api/games/{game_id}")
        current_api = api_a if detail["current_player_id"] == user_a["id"] else api_b
        other_api = api_b if current_api is api_a else api_a
        current_api.post(f"/api/games/{game_id}/resign", {"request_id": str(uuid.uuid4())})
        tab_a.wait_js(f"location.pathname === '/games/{game_id}/result'", timeout=15)
        tab_a.wait_text("完整对战记录")
        tab_a.screenshot("n02_result_from_socket.png")
        print("   对局结束经 Socket 实时推送，页面自动跳转结果页")

        print("B) 人机对战：主页入口 → 创建房间页 → 自动邀请机器人 → 开始游戏 → 机器人自动接诗")
        tab_a.navigate(app_url + "/")
        tab_a.wait_text("人机对战")
        ok = tab_a.eval(
            "(() => { const card = [...document.querySelectorAll('a.entry-card')]"
            ".find(a => (a.innerText || '').includes('人机对战')); if (!card) return false; card.click(); return true; })()"
        )
        assert ok, "主页未找到人机对战入口"
        tab_a.wait_js("location.pathname === '/rooms/create' && location.search.includes('mode=bot')")
        tab_a.wait_text("创建并邀请机器人")
        tab_a.wait_text("人机对战")
        tab_a.screenshot("n03_bot_create_page.png")
        tab_a.set_input_by_placeholder("2~30 个字符", f"人机对战局{stamp}")
        tab_a.eval("document.querySelector('input.el-radio__original[value=\"CUSTOM\"]').click()")
        tab_a.wait_text("自定义令字")
        bot_keyword = "花"
        tab_a.set_input_by_placeholder("输入单个汉字", bot_keyword)
        tab_a.click_button("创建并邀请机器人")
        tab_a.wait_js(r"/^\/rooms\/\d+$/.test(location.pathname)", timeout=15)
        bot_room_id = int(tab_a.eval("Number(location.pathname.split('/').pop())"))
        tab_a.wait_text("机器人")
        tab_a.wait_text("2/2")
        tab_a.wait_text("机器人已就座")
        room_detail = api_a.get(f"/api/rooms/{bot_room_id}")
        bots = [p for p in room_detail["players"] if p.get("is_bot")]
        assert len(bots) == 1
        bot_name = bots[0]["username"]
        print(f"   机器人已自动入座：{bot_name}")
        tab_a.screenshot("n04_bot_waiting_room.png")

        # 用户点击开始游戏后才进入对局
        tab_a.click_button("开始游戏")
        tab_a.wait_js(r"/^\/games\/\d+$/.test(location.pathname)", timeout=15)
        bot_game_id = int(tab_a.eval("Number(location.pathname.split('/').pop())"))
        tab_a.wait_text("本局令字")
        game_detail = api_a.get(f"/api/games/{bot_game_id}")
        assert game_detail["keyword"] == bot_keyword
        assert any(p.get("is_bot") for p in (game_detail["player1"], game_detail["player2"]))
        tab_a.screenshot("n05_bot_battle_started.png")

        moves_js = "document.querySelectorAll('.move-item').length"
        for round_idx in range(2):
            # 等待轮到人类（若机器人先手，其会先自动落子）
            tab_a.wait_text("轮到你作答", timeout=15)
            detail = api_a.get(f"/api/games/{bot_game_id}")
            assert detail["status"] == "PLAYING"
            used = set()
            for m in detail["moves"]:
                if m.get("matched_text"):
                    used.add(m["matched_text"])
                used.add((m.get("submitted_text") or "").strip())
            lines = api_a.get(f"/api/poems/keyword/{bot_keyword}", {"page_size": 40})["items"]
            pick = next(item for item in lines
                        if item["match_text"] not in used and len(item["original_text"]) <= 100)
            before = tab_a.eval(moves_js)
            tab_a.set_input_by_placeholder("例如：明月几时有", pick["original_text"])
            tab_a.click_button("提交诗句")
            # 人类落子(+1) + 机器人自动应战(+1) → 再次轮到人类
            tab_a.wait_js(f"document.querySelectorAll('.move-item').length >= {before + 2}", timeout=18)
            tab_a.wait_text("轮到你作答", timeout=15)
            after_detail = api_a.get(f"/api/games/{bot_game_id}")
            bot_moves = [m for m in after_detail["moves"]
                         if m["player_id"] == bots[0]["id"] and m["is_valid"]]
            assert len(bot_moves) >= round_idx + 1, "机器人应已自动应战"
            assert all(bot_keyword in m["matched_text"] for m in bot_moves)
            print(f"   第 {round_idx + 1} 轮：人类提交「{pick['original_text'].strip()}」→ "
                  f"机器人应战「{bot_moves[-1]['submitted_text'].strip()}」")
        tab_a.screenshot("n06_bot_battle_after_rounds.png")

        # 放弃 → 结果页显示机器人标识
        tab_a.click_button("放弃本局")
        tab_a.wait_text(RESIGN_CONFIRM_TEXT)
        tab_a.click_button("确定放弃", scope="document.querySelector('.el-message-box')")
        tab_a.wait_js(f"location.pathname === '/games/{bot_game_id}/result'", timeout=15)
        tab_a.wait_text("主动放弃")
        tab_a.wait_text(bot_name)
        tab_a.wait_text("机器人")
        tab_a.screenshot("n07_bot_result.png")

        # 游戏记录显示机器人对手
        tab_a.navigate(app_url + "/history")
        tab_a.wait_text("游戏记录")
        tab_a.wait_text(bot_name)
        tab_a.wait_text("机器人")
        tab_a.screenshot("n08_history_with_bot.png")
        print("   人机对战完整流程通过（入口/入座/开局/自动应战/结算/历史）")

        print("C) 开始按钮反馈 + 房间自动解散")
        # 单人民房：点击开始游戏应有明确提示而不是无反应
        tab_a.navigate(app_url + "/rooms/create")
        tab_a.wait_text("创建房间")
        tab_a.set_input_by_placeholder("2~30 个字符", f"单人民房{stamp}")
        tab_a.click_button("创建房间")
        tab_a.wait_js(r"/^\/rooms\/\d+$/.test(location.pathname)")
        solo_room_id = int(tab_a.eval("Number(location.pathname.split('/').pop())"))
        tab_a.wait_text("等待玩家加入")
        tab_a.click_button("开始游戏")
        tab_a.wait_text("需要两名玩家才能开始游戏", timeout=6)
        assert tab_a.eval(r"/^\/rooms\/\d+$/.test(location.pathname)")
        tab_a.screenshot("n09_start_button_hint.png")
        # 离开房间（单人）→ 确认文案提示解散 → 房间解散并从数据库删除，大厅不再展示
        tab_a.click_button("离开房间")
        tab_a.wait_text("房间将自动解散")
        tab_a.click_button("确定离开", scope="document.querySelector('.el-message-box')")
        tab_a.wait_js("location.pathname === '/lobby'", timeout=10)
        r_solo = api_a.s.get(f"{api_url}/api/rooms/{solo_room_id}", timeout=20)
        assert r_solo.status_code == 404 and r_solo.json()["code"] == 2001, r_solo.text
        lobby = api_a.get("/api/rooms", {"page_size": 50})
        assert all(i["id"] != solo_room_id for i in lobby["items"])
        assert all(i["status"] == "WAITING" and i["player_count"] == 1 for i in lobby["items"])
        solo_room_name = f"单人民房{stamp}"
        tab_a.wait_js("document.body.innerText.includes('游戏大厅')")
        time.sleep(0.4)
        assert solo_room_name not in (tab_a.eval("document.body.innerText") or "")
        print("   开始按钮人数不足有提示；单人离开后房间自动解散并删除（404/2001，大厅不展示）")

        # API 复核：房主离开 → 移交；最后一人离开 → 解散并删除
        r2 = api_a.post("/api/rooms", {"room_name": f"移交测试{stamp}", "keyword_mode": "RANDOM"})
        api_b.post(f"/api/rooms/{r2['id']}/join")
        api_a.post(f"/api/rooms/{r2['id']}/leave")
        after = api_a.get(f"/api/rooms/{r2['id']}")
        assert after["status"] == "WAITING" and after["host"]["id"] == user_b["id"] and after["player_count"] == 1
        # 单人等待房间（此时由 B 持有）应出现在大厅列表
        lobby = api_a.get("/api/rooms", {"page_size": 50})
        assert any(i["id"] == r2["id"] and i["player_count"] == 1 for i in lobby["items"])
        api_b.post(f"/api/rooms/{r2['id']}/leave")
        r_after = api_a.s.get(f"{api_url}/api/rooms/{r2['id']}", timeout=20)
        assert r_after.status_code == 404 and r_after.json()["code"] == 2001, r_after.text
        lobby = api_a.get("/api/rooms", {"page_size": 50})
        assert all(i["id"] != r2["id"] for i in lobby["items"])
        print("   房主离开自动移交；最后一名玩家离开后房间自动解散并删除")

        print("D) 自定义令字合法性校验（前端 + 后端）")
        tab_a.navigate(app_url + "/rooms/create")
        tab_a.wait_text("创建房间")
        tab_a.set_input_by_placeholder("2~30 个字符", f"非法令字房间{stamp}")
        tab_a.eval("document.querySelector('input.el-radio__original[value=\"CUSTOM\"]').click()")
        tab_a.wait_text("自定义令字")
        tab_a.set_input_by_placeholder("输入单个汉字", "龘")
        tab_a.click_button("创建房间")
        tab_a.wait_text("不在合法令字库中", timeout=8)
        assert tab_a.eval(r"/^\/rooms\/create$/.test(location.pathname)"), "非法令字不应创建成功"
        tab_a.screenshot("n10_custom_keyword_invalid.png")
        # 后端同样拒绝（即便绕过前端校验）
        raw_resp = requests.post(
            api_url + "/api/rooms",
            json={"room_name": f"非法令字后端{stamp}", "keyword_mode": "CUSTOM",
                  "custom_keyword": "龘", "timeout_seconds": 60},
            headers={"Authorization": f"Bearer {token_a}"}, timeout=20,
        )
        assert raw_resp.status_code == 400, raw_resp.text
        raw_body = raw_resp.json()
        assert raw_body["code"] == 2007 and "不在合法令字库中" in raw_body["message"], raw_body
        print("   非法令字被前端表单校验拦截，后端接口返回 2007 同样拒绝")

        print("E) 添加诗词到题库 → 我的诗词管理（修改/删除）→ 对局中使用新增诗句")
        tab_a.navigate(app_url + "/")
        tab_a.wait_text("添加诗词")
        clicked = tab_a.eval(
            "(() => { const card = [...document.querySelectorAll('a.entry-card')]"
            ".find(a => (a.innerText || '').includes('添加诗词')); if (!card) return false; card.click(); return true; })()"
        )
        assert clicked, "主页未找到「添加诗词」入口"
        tab_a.wait_js("location.pathname === '/poems/mine'", timeout=10)
        tab_a.wait_text("我的诗词")
        poem_title = f"新亭投稿{stamp}"
        edited_title = f"新亭投稿改{stamp}"
        poem_line = "月映新亭投稿句"
        poem_content = "月映新亭投稿句，清风入我怀。\n花发新枝满院香。"
        tab_a.set_input_by_placeholder("如：静夜思", poem_title)
        tab_a.set_input_by_placeholder("如：李白", "投稿诗人")
        tab_a.set_input_by_placeholder("选填，如：用户原创", "测试诗社")
        filled = tab_a.eval(
            "(() => { const el = document.querySelector('textarea'); if (!el) return false;"
            " const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;"
            " setter.call(el, %s);"
            " el.dispatchEvent(new Event('input', { bubbles: true }));"
            " el.dispatchEvent(new Event('change', { bubbles: true }));"
            " return true; })()" % json.dumps(poem_content)
        )
        assert filled, "未找到诗词正文输入框"
        tab_a.wait_text("共 3 句")
        tab_a.click_button("添加到题库")
        tab_a.wait_text(poem_title, timeout=10)
        tab_a.wait_text("已添加到题库", timeout=8)
        tab_a.screenshot("n11_my_poems_added.png")
        mine = api_a.get("/api/poems/mine", {"page_size": 50})
        created_items = [i for i in mine["items"] if i["title"] == poem_title]
        assert len(created_items) == 1, mine
        poem_id = created_items[0]["id"]
        created_detail = api_a.get(f"/api/poems/{poem_id}")
        assert created_detail["author"] == "投稿诗人"
        assert len(created_detail["lines"]) == 3
        assert created_detail["can_manage"] is True

        # 诗词库检索可见并带「我的投稿」标记
        tab_a.navigate(app_url + "/poems")
        tab_a.wait_text("诗词库")
        tab_a.set_input_by_placeholder("作品名称", poem_title)
        tab_a.click_button("搜索")
        tab_a.wait_text(poem_title, timeout=8)
        tab_a.wait_text("我的投稿")
        tab_a.screenshot("n12_poem_library_submission.png")

        # 使用新增诗句进行真实对局（浏览器提交给机器人）
        b_room = api_a.post("/api/rooms", {
            "room_name": f"投稿验证局{stamp}", "keyword_mode": "CUSTOM",
            "custom_keyword": "月", "timeout_seconds": 60,
        })
        with_bot = api_a.post(f"/api/rooms/{b_room['id']}/add-bot")
        bot_uid = [p for p in with_bot["players"] if p.get("is_bot")][0]["id"]
        api_a.post(f"/api/rooms/{b_room['id']}/start")
        tab_a.navigate(app_url + f"/rooms/{b_room['id']}")
        tab_a.wait_js(r"/^\/games\/\d+$/.test(location.pathname)", timeout=15)
        poem_game_id = int(tab_a.eval("Number(location.pathname.split('/').pop())"))
        tab_a.wait_text("本局令字")
        # 若机器人先手，等待其自动落子回到人类回合
        tab_a.wait_text("轮到你作答", timeout=18)
        moves_before = tab_a.eval("document.querySelectorAll('.move-item').length") or 0
        tab_a.set_input_by_placeholder("例如：明月几时有", poem_line)
        tab_a.click_button("提交诗句")
        human_move = None
        bot_replied = False
        deadline = time.time() + 12
        while time.time() < deadline:
            gd = api_a.get(f"/api/games/{poem_game_id}")
            human_moves = [m for m in gd["moves"]
                           if m["player_id"] != bot_uid and poem_line in (m.get("submitted_text") or "")]
            if human_moves:
                human_move = human_moves[0]
            if human_move and any(m["player_id"] == bot_uid and m["is_valid"] for m in gd["moves"]):
                bot_replied = True
                break
            time.sleep(0.4)
        assert human_move is not None and human_move["is_valid"] is True, gd
        assert human_move["poem"] and human_move["poem"]["title"] == poem_title, human_move
        assert bot_replied, "机器人应在新增诗句提交后自动应战"
        tab_a.wait_text("轮到你作答", timeout=15)
        tab_a.screenshot("n13_poem_used_in_battle.png")
        print(f"   对局中成功提交新增诗句「{poem_line}」→ 判定有效（《{poem_title}》），机器人自动应战")
        tab_a.click_button("放弃本局")
        tab_a.wait_text(RESIGN_CONFIRM_TEXT)
        tab_a.click_button("确定放弃", scope="document.querySelector('.el-message-box')")
        tab_a.wait_js(f"location.pathname === '/games/{poem_game_id}/result'", timeout=15)
        tab_a.wait_text("完整对战记录")
        tab_a.wait_text(poem_title, timeout=8)

        # 我的诗词：修改
        tab_a.navigate(app_url + "/poems/mine")
        tab_a.wait_text(poem_title)
        tab_a.click_button("修改")
        tab_a.wait_text("修改诗词")
        tab_a.set_input_by_placeholder("如：静夜思", edited_title)
        tab_a.click_button("保存修改")
        tab_a.wait_text(edited_title, timeout=10)
        tab_a.wait_text("已保存", timeout=8)
        updated_detail = api_a.get(f"/api/poems/{poem_id}")
        assert updated_detail["title"] == edited_title
        assert len(updated_detail["lines"]) == 3
        tab_a.screenshot("n14_my_poems_edited.png")

        # 我的诗词：删除（二次确认）
        tab_a.click_button("删除")
        tab_a.wait_text("确定删除")
        tab_a.click_button("确定删除", scope="document.querySelector('.el-message-box')")
        tab_a.wait_js("document.querySelectorAll('.my-poem-card').length === 0", timeout=10)
        tab_a.wait_text("已删除", timeout=8)
        mine_after = api_a.get("/api/poems/mine", {"page_size": 50})
        assert all(i["id"] != poem_id for i in mine_after["items"])
        raw_deleted = api_a.s.get(f"{api_url}/api/poems/{poem_id}", timeout=20)
        assert raw_deleted.status_code == 404 and raw_deleted.json()["code"] == 5001, raw_deleted.text
        tab_a.screenshot("n15_my_poems_deleted.png")
        print("   我的诗词：添加 / 诗词库检索 / 对局使用 / 修改 / 删除 全流程通过")

        print("F) 错题本清空 + 自定义头像上传与恢复默认头像")
        # 通过真实对局让用户 A 产生一条错题
        m_room = api_a.post("/api/rooms", {
            "room_name": f"错题清空验证{stamp}", "keyword_mode": "CUSTOM",
            "custom_keyword": "月", "timeout_seconds": 60,
        })
        api_b.post(f"/api/rooms/{m_room['id']}/join")
        m_game = api_a.post(f"/api/rooms/{m_room['id']}/start")["game"]
        if m_game["current_player_id"] == user_b["id"]:
            real_line = api_b.get("/api/poems/keyword/月", {"page_size": 1})["items"][0]["original_text"]
            api_b.post(f"/api/games/{m_game['id']}/submit",
                       {"content": real_line, "request_id": str(uuid.uuid4())})
        wrong_line = f"错题清空标记{stamp}"
        wrong_resp = api_a.post(f"/api/games/{m_game['id']}/submit",
                                {"content": wrong_line, "request_id": str(uuid.uuid4())})
        assert wrong_resp["valid"] is False, wrong_resp
        mistakes_before = api_a.get("/api/mistakes", {"page_size": 50})
        assert any(i["original_input"] == wrong_line for i in mistakes_before["items"])

        tab_a.navigate(app_url + "/mistakes")
        tab_a.wait_text("错题本")
        tab_a.wait_text(wrong_line)
        tab_a.click_button("清空错题本")
        tab_a.wait_text("确定清空全部错题")
        tab_a.click_button("确定清空", scope="document.querySelector('.el-message-box')")
        tab_a.wait_text("暂无错题记录", timeout=10)
        assert api_a.get("/api/mistakes", {"page_size": 50})["total"] == 0
        tab_a.screenshot("n16_mistakes_cleared.png")
        print("   错题本清空：二次确认后清空本人全部错题，其他用户不受影响")

        # 生成一个有效的 48x48 PNG 测试头像
        png_dir = Path(tempfile.mkdtemp(prefix="fhl-avatar-"))
        png_path = png_dir / "avatar.png"

        def _chunk(tag, payload):
            return (struct.pack(">I", len(payload)) + tag + payload
                    + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

        w = h = 48
        rows = b"".join(b"\x00" + bytes([159, 58, 43] * w) for _ in range(h))
        png_path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(rows))
            + _chunk(b"IEND", b"")
        )
        tab_a.navigate(app_url + "/profile")
        tab_a.wait_text("账户信息")
        tab_a.wait_text("恢复默认头像")
        assert tab_a.eval("document.querySelectorAll('.account-banner .user-avatar img').length") == 0
        assert tab_a.eval(
            "(() => { const b = [...document.querySelectorAll('.avatar-actions button')]"
            ".find(x => (x.innerText || '').includes('恢复默认头像')); return !!b && b.disabled })()"
        ) is True
        tab_a.set_file_input("input[type=file]", png_path)
        tab_a.wait_text("头像已更新", timeout=10)
        tab_a.wait_js(
            "(() => { const img = document.querySelector('.account-banner .user-avatar img');"
            " return !!img && img.complete && img.naturalWidth > 0 })()", timeout=10)
        prof_after = api_a.get("/api/users/profile")
        avatar_url = prof_after["avatar_url"]
        assert avatar_url and avatar_url.startswith("/api/users/avatars/"), prof_after
        assert tab_a.eval("document.querySelector('.account-banner .user-avatar img')?.getAttribute('src')") == avatar_url
        assert tab_a.eval(
            "(() => { const img = document.querySelector('.user-profile-link img');"
            " return !!img && img.getAttribute('src') === %s })()" % json.dumps(avatar_url)
        ) is True
        raw_avatar = requests.get(api_url + avatar_url, timeout=20)
        assert raw_avatar.status_code == 200 and raw_avatar.content.startswith(b"\x89PNG")
        tab_a.screenshot("n17_profile_avatar_custom.png")
        print("   自定义头像已上传，个人中心与顶栏同步显示")

        tab_a.wait_js(
            "(() => { const b = [...document.querySelectorAll('.avatar-actions button')]"
            ".find(x => (x.innerText || '').includes('恢复默认头像')); return !!b && !b.disabled })()",
            timeout=6,
        )
        tab_a.click_button("恢复默认头像")
        tab_a.wait_text("已恢复默认头像", timeout=10)
        tab_a.wait_js(
            "(() => document.querySelectorAll('.account-banner .user-avatar img').length === 0"
            " && document.querySelectorAll('.user-profile-link img').length === 0)()", timeout=8)
        assert api_a.get("/api/users/profile")["avatar_url"] is None
        assert requests.get(api_url + avatar_url, timeout=20).status_code == 404
        tab_a.screenshot("n18_profile_avatar_restored.png")
        shutil.rmtree(png_dir, ignore_errors=True)
        print("   恢复默认头像成功（按用户名自动生成），旧头像文件已清理")

        all_errors = tab_a.errors() + tab_b.errors()
        if all_errors:
            raise AssertionError(f"页面出现未捕获 JS 错误: {all_errors}")
        print("\n新功能浏览器端到端验证全部通过 ✔（无未捕获 JS 错误）")
    except AssertionError as exc:
        try:
            tab_a.screenshot("99_new_failure.png")
        except Exception:  # noqa: BLE001
            pass
        print("\n验证失败:", exc)
        sys.exit(1)
    finally:
        try:
            tab_a.close()
            tab_b.close()
        except Exception:  # noqa: BLE001
            pass
        edge.close()


if __name__ == "__main__":
    main()
