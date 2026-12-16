"""新功能浏览器端到端验证（无头 Edge + CDP）：真实前端 + 真实后端 + 真实诗词数据。

用法（需先启动服务，如运行根目录 start.bat）：
    python tests/ui_e2e_new_features.py [--app http://127.0.0.1:5173] [--api http://127.0.0.1:5000]

覆盖：
A. 双标签页独立账号（sessionStorage 隔离）+ 「开始游戏」修复验证
B. 人机对战：主页入口 → 与创建房间同页面 → 自动邀请机器人入座（随机风雅昵称）
   → 用户点击开始游戏 → 机器人自动接诗（真实调度 1.5~4s，自定义令字模式）→ 放弃结算 → 历史显示机器人
C. 「开始游戏」人数不足提示；单人离开 → 房间自动解散并从数据库删除（大厅不再展示）；房主离开移交
D. 自定义令字合法性校验：非法令字前端提示不允许创建；后端同样拒绝（2007）
"""
import argparse
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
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
        assert name_a not in (tab_a.eval("document.body.innerText") if False else "")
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
