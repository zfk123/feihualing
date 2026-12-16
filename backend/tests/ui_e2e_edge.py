"""浏览器端到端验证（无头 Edge + CDP）：真实前端（Vite dev）+ 真实后端 + 真实诗词数据。

用法（需先启动后端 python run.py 与前端 npm run dev）：
    python tests/ui_e2e_edge.py [--app http://127.0.0.1:5173] [--api http://127.0.0.1:5000]

流程：注册（界面）→ 首页 → 大厅 → 创建房间（自定义令字 月）→ 脚本玩家加入 →
开局对战（Socket 实时同步）→ 无效提交判负 → 结果页 → 错题本（详情）→ 游戏记录 →
个人中心 → 放弃本局（二次确认文案校验）→ 诗词库（检索/详情/令字查句）→ 退出登录。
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
DEBUG_PORT = 9222
RESIGN_CONFIRM_TEXT = "确定要放弃本局游戏吗？放弃后将立即判负，对手获胜，且无法撤销。"


class Browser:
    def __init__(self):
        exe = next((p for p in EDGE_CANDIDATES if Path(p).exists()), None)
        if not exe:
            raise RuntimeError("未找到 Edge/Chrome 可执行文件")
        profile_dir = tempfile.mkdtemp(prefix="fhl-edge-")
        self.proc = subprocess.Popen(
            [
                exe, "--headless=new", f"--remote-debugging-port={DEBUG_PORT}",
                f"--user-data-dir={profile_dir}", "--window-size=1440,960",
                "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                "--lang=zh-CN", "about:blank",
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.profile_dir = profile_dir
        base = f"http://127.0.0.1:{DEBUG_PORT}"
        for _ in range(60):
            try:
                requests.get(base + "/json/version", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.25)
        else:
            raise RuntimeError("Edge 调试端口未就绪")
        tab = requests.put(base + "/json/new?about:blank", timeout=5).json()
        self.ws = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=60)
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
            raise RuntimeError(f"JS 执行异常: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def wait_js(self, expression, timeout=12.0, desc=None):
        deadline = time.time() + timeout
        last_exc = None
        while time.time() < deadline:
            try:
                if self.eval(expression):
                    return True
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
            time.sleep(0.25)
        raise AssertionError(f"等待超时: {desc or expression}" + (f" ({last_exc})" if last_exc else ""))

    def wait_text(self, text, timeout=12.0):
        return self.wait_js(f"document.body.innerText.includes({json.dumps(text)})", timeout, f"页面文本: {text}")

    def wait_path(self, prefix, timeout=12.0):
        return self.wait_js(f"location.pathname.startsWith({json.dumps(prefix)})", timeout, f"路径: {prefix}")

    def screenshot(self, name):
        SHOT_DIR.mkdir(parents=True, exist_ok=True)
        data = self.send("Page.captureScreenshot", {"format": "png"})["data"]
        path = SHOT_DIR / name
        path.write_bytes(base64.b64decode(data))
        print(f"   截图: {path.name}")
        return path

    def set_input(self, selector_js, value):
        ok = self.eval(
            "(() => { const el = %s; if (!el) return false;"
            " const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
            " setter.call(el, %s);"
            " el.dispatchEvent(new Event('input', {bubbles: true}));"
            " el.dispatchEvent(new Event('change', {bubbles: true}));"
            " return true; })()" % (selector_js, json.dumps(value))
        )
        if not ok:
            raise AssertionError(f"找不到输入框: {selector_js}")

    def set_input_by_placeholder(self, placeholder_part, value):
        self.set_input(
            "([...document.querySelectorAll('input')].find(el => (el.getAttribute('placeholder') || '').includes(%s)))"
            % json.dumps(placeholder_part),
            value,
        )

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
        try:
            self.proc.terminate()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(self.profile_dir, ignore_errors=True)


class ScriptPlayer:
    """第二个玩家：通过 API 参与对局，与浏览器中的玩家实时对战。"""

    def __init__(self, api_base, username):
        self.base = api_base.rstrip("/")
        self.s = requests.Session()
        password = "scriptPass123"
        r = self.s.post(self.base + "/api/auth/register",
                        json={"username": username, "password": password, "confirm_password": password}, timeout=15)
        assert r.json()["code"] == 0, r.text
        r = self.s.post(self.base + "/api/auth/login",
                        json={"username": username, "password": password}, timeout=15)
        data = r.json()["data"]
        self.token = data["token"]
        self.user_id = data["user"]["id"]
        self.username = username
        self.s.headers["Authorization"] = f"Bearer {self.token}"

    def _ok(self, resp):
        assert resp.status_code == 200, resp.text[:300]
        body = resp.json()
        assert body["code"] == 0, body
        return body["data"]

    def join(self, room_id):
        return self._ok(self.s.post(f"{self.base}/api/rooms/{room_id}/join", timeout=15))

    def game_detail(self, game_id):
        return self._ok(self.s.get(f"{self.base}/api/games/{game_id}", timeout=15))

    def submit(self, game_id, content):
        return self._ok(self.s.post(f"{self.base}/api/games/{game_id}/submit",
                                    json={"content": content, "request_id": str(uuid.uuid4())}, timeout=15))

    def pick_line(self, keyword):
        data = self._ok(self.s.get(f"{self.base}/api/poems/keyword/{keyword}", params={"page_size": 5}, timeout=15))
        assert data["total"] > 0
        return data["items"][0]["original_text"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", default="http://127.0.0.1:5173")
    parser.add_argument("--api", default="http://127.0.0.1:5000")
    args = parser.parse_args()
    app_url, api_url = args.app.rstrip("/"), args.api.rstrip("/")
    stamp = str(int(time.time()))[-6:]
    username = f"ui_{stamp}"

    b = Browser()
    all_errors = []
    try:
        print("1) 注册页面：填写表单并注册（自动登录）")
        b.navigate(app_url + "/register")
        b.wait_text("注册账号")
        b.screenshot("01_register.png")
        b.set_input_by_placeholder("中文、英文、数字或下划线", username)
        b.set_input_by_placeholder("至少 8 位", "uiPass12345")
        b.set_input_by_placeholder("请再次输入密码", "uiPass12345")
        b.click_button("注册")
        b.wait_path("/")
        b.wait_text(username)
        b.wait_text("游戏大厅")
        my_id = b.eval("JSON.parse(sessionStorage.getItem('fhl_user')).id")
        token = b.eval("sessionStorage.getItem('fhl_token')")
        assert my_id and token
        b.screenshot("02_home.png")
        print("   注册成功并自动登录，首页展示欢迎信息")

        print("2) 游戏大厅")
        b.navigate(app_url + "/lobby")
        b.wait_text("游戏大厅")
        b.wait_js("document.querySelectorAll('.el-table').length > 0")
        b.screenshot("03_lobby.png")

        print("3) 创建房间（自定义令字 月）")
        b.navigate(app_url + "/rooms/create")
        b.wait_text("创建房间")
        b.set_input_by_placeholder("2~30 个字符", f"浏览器联调局{stamp}")
        b.eval("document.querySelector('input.el-radio__original[value=\"CUSTOM\"]').click()")
        b.wait_text("自定义令字")
        b.set_input_by_placeholder("输入单个汉字", "月")
        b.screenshot("04_create_room.png")
        b.click_button("创建房间")
        b.wait_js(r"/^\/rooms\/\d+$/.test(location.pathname)")
        room_id = int(b.eval("Number(location.pathname.split('/').pop())"))
        b.wait_text("对局玩家")
        b.wait_text("等待玩家加入")

        print("4) 脚本玩家加入（API），浏览器房间页实时更新")
        player_b = ScriptPlayer(api_url, f"ui_b_{stamp}")
        player_b.join(room_id)
        b.wait_text(player_b.username)  # socket player_joined 实时刷新
        b.wait_text("2/2")
        b.screenshot("05_waiting_room.png")

        print("5) 房主点击「开始游戏」→ 进入对战页")
        b.click_button("开始游戏")
        b.wait_js(r"/^\/games\/\d+$/.test(location.pathname)")
        game_id = int(b.eval("Number(location.pathname.split('/').pop())"))
        b.wait_text("本局令字")
        b.wait_js("document.body.innerText.includes('月')")
        b.screenshot("06_battle_started.png")

        detail = player_b.game_detail(game_id)
        assert detail["keyword"] == "月"
        if detail["current_player_id"] == player_b.user_id:
            # 脚本玩家先手：从真实诗词库取一句含令字的诗句提交，浏览器端通过 Socket 实时看到
            remote_line = player_b.pick_line("月")
            result = player_b.submit(game_id, remote_line)
            assert result["valid"] is True, result
            b.wait_text(remote_line.strip())
            b.wait_text(result["move"]["poem"]["author"])
            print(f"   脚本玩家先手提交真实诗句「{remote_line.strip()}」，浏览器诗句流实时出现（{result['move']['poem']['author']}）")
            b.screenshot("07_battle_after_remote_move.png")

        print("6) 浏览器玩家提交不含令字的诗句「不知天上宫阙」→ 判负 → 结果页")
        b.set_input_by_placeholder("例如：明月几时有", "不知天上宫阙")
        b.click_button("提交诗句")
        b.wait_path(f"/games/{game_id}/result", timeout=15)
        b.wait_text("惜败一局")
        b.wait_text("不含令字")
        b.wait_text("不知天上宫阙")
        b.wait_text("水调歌头")
        b.screenshot("08_result_lose.png")
        print("   判负原因与完整对战记录展示正确")

        print("7) 错题本：自动记录了刚才的错误提交，查看详情")
        b.navigate(app_url + "/mistakes")
        b.wait_text("错题本")
        b.wait_text("不知天上宫阙")
        b.wait_text("不含令字")
        b.screenshot("09_mistakes.png")
        b.click_button("详情")
        b.wait_text("错题详情")
        b.wait_text("苏轼")
        b.screenshot("10_mistake_detail.png")
        b.eval("document.querySelector('.el-drawer__close-btn')?.click()")
        time.sleep(0.4)

        print("8) 游戏记录与个人中心")
        b.navigate(app_url + "/history")
        b.wait_text("游戏记录")
        b.wait_text("不含令字")
        b.wait_js("document.body.innerText.includes(" + json.dumps(player_b.username) + ")")
        b.screenshot("11_history.png")
        b.navigate(app_url + "/profile")
        b.wait_text("对战统计")
        b.wait_text("错题数量")
        b.screenshot("12_profile.png")

        print("9) 第二局：房主放弃本局（二次确认文案校验）")
        b.navigate(app_url + "/rooms/create")
        b.wait_text("创建房间")
        b.set_input_by_placeholder("2~30 个字符", f"浏览器放弃局{stamp}")
        b.click_button("创建房间")
        b.wait_js(r"/^\/rooms\/\d+$/.test(location.pathname)")
        room2 = int(b.eval("Number(location.pathname.split('/').pop())"))
        b.wait_text("等待玩家加入")
        player_b.join(room2)
        b.wait_text(player_b.username)
        b.click_button("开始游戏")
        b.wait_js(r"/^\/games\/\d+$/.test(location.pathname)")
        game2 = int(b.eval("Number(location.pathname.split('/').pop())"))
        detail2 = player_b.game_detail(game2)
        if detail2["current_player_id"] == player_b.user_id:
            line = player_b.pick_line(detail2["keyword"])
            assert player_b.submit(game2, line)["valid"] is True
            b.wait_text(line.strip())
        b.click_button("放弃本局")
        b.wait_text(RESIGN_CONFIRM_TEXT)
        b.screenshot("13_resign_confirm.png")
        b.click_button("确定放弃", scope="document.querySelector('.el-message-box')")
        b.wait_path(f"/games/{game2}/result", timeout=15)
        b.wait_text("惜败一局")
        b.wait_text("主动放弃")
        b.screenshot("14_result_resigned.png")
        print("   放弃确认文案与结果展示正确")

        print("10) 诗词库：检索作品、查看全文与来源核验、令字查句")
        b.navigate(app_url + "/poems")
        b.wait_text("诗词库")
        b.wait_text("作品检索")
        b.set_input_by_placeholder("作品名称", "水调歌头")
        b.set_input_by_placeholder("作者", "苏轼")
        b.click_button("搜索")
        b.wait_text("水调歌头")
        b.wait_text("苏轼")
        b.screenshot("15_poem_search.png")
        b.click_button("查看全文")
        b.wait_text("来源与核验信息")
        b.wait_text("chinese-poetry")
        b.wait_js("document.body.innerText.includes('未核验') || document.body.innerText.includes('已核验')")
        b.screenshot("16_poem_detail.png")
        b.eval("document.querySelector('.el-dialog__headerbtn')?.click()")
        time.sleep(0.4)
        b.eval("[...document.querySelectorAll('.el-tabs__item')].find(t => t.innerText.includes('令字查句')).click()")
        b.wait_text("查询含该字的诗句")
        b.set_input_by_placeholder("输入单个汉字", "月")
        b.click_button("查询含该字的诗句")
        b.wait_js("document.body.innerText.includes('明月')")
        b.screenshot("17_keyword_lines.png")

        print("11) 退出登录（顶栏按钮）")
        b.click_button("退出登录")
        b.wait_path("/login")
        assert b.eval("sessionStorage.getItem('fhl_token')") is None
        b.screenshot("18_login_after_logout.png")

        for err in b.errors():
            all_errors.append(err)
        if all_errors:
            raise AssertionError(f"页面出现未捕获 JS 错误: {all_errors}")
        print("\n浏览器端到端验证全部通过 ✔（无未捕获 JS 错误）")
    except AssertionError as exc:
        all_errors.extend(b.errors())
        try:
            b.screenshot("99_failure.png")
        except Exception:  # noqa: BLE001
            pass
        print("\n浏览器验证失败:", exc)
        print("页面未捕获错误:", all_errors)
        sys.exit(1)
    finally:
        b.close()


if __name__ == "__main__":
    main()
