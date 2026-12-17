"""飞花令本地一键启动：同窗口输出启动后端(Flask/gevent)与前端(Vite dev)。

- 由项目根目录 start.bat 调用（也可直接 `python tools/run_local.py`）。
- 关闭控制台窗口或按 Ctrl+C 时，前端与后端全部服务随之停止：
  Windows 下将两个子进程放入启用 KILL_ON_JOB_CLOSE 的 Job Object，
  父进程退出（窗口关闭/异常）时操作系统自动终止全部子进程。
"""
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
BACKEND_PORT = 5000
FRONTEND_PORT = 5173

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass


def log(msg: str = "") -> None:
    print(msg, flush=True)


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_http_ready(url: str, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except urllib.error.HTTPError:
            return True  # 401 等已说明服务在监听
        except Exception:  # noqa: BLE001
            time.sleep(0.3)
    return False


class WinJob:
    """Windows Job Object：句柄关闭时终止全部加入其中的进程。"""

    def __init__(self):
        self.handle = None
        if os.name != "nt":
            return
        from ctypes import wintypes

        self.kernel32 = ctypes.windll.kernel32

        class BasicLimit(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IoCounters(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_uint64) for name in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
                )
            ]

        class ExtendedLimit(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimit),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        self._extended_limit_cls = ExtendedLimit
        job = self.kernel32.CreateJobObjectW(None, None)
        if job:
            info = ExtendedLimit()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            ok = self.kernel32.SetInformationJobObject(
                job, 9, ctypes.byref(info), ctypes.sizeof(info)
            )
            if ok:
                self.handle = job
            else:
                self.kernel32.CloseHandle(job)

    def add(self, proc: subprocess.Popen) -> None:
        if os.name == "nt" and self.handle:
            try:
                self.kernel32.AssignProcessToJobObject(self.handle, int(proc._handle))
            except Exception:  # noqa: BLE001
                pass

    def close(self) -> None:
        if os.name == "nt" and self.handle:
            try:
                self.kernel32.CloseHandle(self.handle)
            except Exception:  # noqa: BLE001
                pass
            self.handle = None


def find_backend_python() -> Path:
    candidates = [
        BACKEND / ".venv" / "Scripts" / "python.exe",
        BACKEND / ".venv" / "bin" / "python",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


_DB_CHECK_SCRIPT = r"""
import json
from sqlalchemy import create_engine, inspect, text
from app.config import database_uri

uri = database_uri()
options = {"pool_pre_ping": True}
if uri.startswith("mysql"):
    options["connect_args"] = {"connect_timeout": 5}
try:
    engine = create_engine(uri, **options)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        if "poems" not in tables:
            print(json.dumps({"status": "NO_SCHEMA"}))
        else:
            count = conn.execute(text("SELECT COUNT(*) FROM poems")).scalar()
            print(json.dumps({"status": "OK", "poems": int(count)}))
    engine.dispose()
except Exception as exc:  # noqa: BLE001
    message = str(exc)
    if "Unknown database" in message or "(1049," in message:
        kind = "NO_DATABASE"
    else:
        kind = "CONNECT_FAILED"
    print(json.dumps({"status": kind, "error": message.splitlines()[0][:300]}))
"""


def check_database(backend_python: Path) -> tuple[str, object]:
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    result = subprocess.run(
        [str(backend_python), "-c", _DB_CHECK_SCRIPT],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    for line in reversed(result.stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if payload.get("status") == "OK":
            return "OK", payload.get("poems", 0)
        if payload.get("status") == "NO_SCHEMA":
            return "NO_SCHEMA", None
        return payload.get("status", "ERROR"), payload.get("error", "")
    detail = (result.stderr or result.stdout or "").strip().splitlines()
    return "ERROR", detail[-1] if detail else "数据库检查脚本执行失败"


def ensure_database(backend_python: Path) -> bool:
    status, detail = check_database(backend_python)
    if status == "NO_SCHEMA":
        log("首次运行：正在初始化数据库表结构（flask db upgrade）...")
        env = os.environ.copy()
        env["SWEEPER_ENABLED"] = "0"
        env.setdefault("PYTHONUTF8", "1")
        result = subprocess.run(
            [str(backend_python), "-m", "flask", "--app", "run", "db", "upgrade"],
            cwd=str(BACKEND), env=env,
        )
        if result.returncode != 0:
            log("[错误] 数据库初始化失败，请查看上方输出")
            return False
        status, detail = check_database(backend_python)
    if status == "NO_DATABASE":
        log("[错误] MySQL 数据库不存在，请先执行初始化脚本建库授权：")
        log("       mysql -u root -p < deployment/init_mysql.sql")
        log("       并确认 backend\\.env 中 DATABASE_URL 的库名与账号一致")
        return False
    if status == "CONNECT_FAILED":
        log("[错误] 无法连接数据库：" + str(detail or "未知错误"))
        log("       请确认 MySQL 服务已启动（Windows 服务 MySQL84 / Linux mysql.service）")
        log("       检查 backend\\.env 中 DATABASE_URL 的主机、端口、账号与密码")
        log("       若已有 SQLite 数据，可执行 deployment\\migrate_sqlite_to_mysql.bat 迁入")
        return False
    if status != "OK":
        log("[错误] 数据库检查失败：" + str(detail or "未知错误"))
        return False
    poems = int(detail or 0)
    if poems == 0:
        log("[提示] 诗词库为空，游戏可登录但无法对局；可迁移旧 SQLite 数据到 MySQL：")
        log("       deployment\\migrate_sqlite_to_mysql.bat")
        log("       或按 docs/DEPLOYMENT.md §4.4 构建诗词数据后执行迁移脚本")
    return True


def terminate(proc: subprocess.Popen) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    log("=" * 60)
    log(" 飞花令 · 本地测试启动器")
    log("=" * 60)

    if port_in_use(BACKEND_PORT):
        log(f"[错误] 端口 {BACKEND_PORT} 已被占用，请先关闭已运行的后端服务后重试")
        return 1
    if port_in_use(FRONTEND_PORT):
        log(f"[错误] 端口 {FRONTEND_PORT} 已被占用，请先关闭已运行的前端服务后重试")
        return 1

    backend_python = find_backend_python()
    if backend_python is None:
        log("[错误] 未找到后端虚拟环境 backend\\.venv")
        log("        请先执行：cd backend && python -m venv .venv && .venv\\Scripts\\pip install -r requirements.txt")
        return 1
    vite_js = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite_js.exists():
        log("[错误] 未找到前端依赖 frontend\\node_modules")
        log("        请先执行：cd frontend && npm install")
        return 1
    node = shutil.which("node")
    if node is None:
        log("[错误] 未找到 node，可执行文件不在 PATH 中")
        return 1

    if not ensure_database(backend_python):
        return 1

    job = WinJob()
    backend_proc = None
    frontend_proc = None
    try:
        log(f"启动后端: {backend_python} run.py")
        backend_env = os.environ.copy()
        backend_env.setdefault("PYTHONUTF8", "1")
        backend_proc = subprocess.Popen([str(backend_python), "run.py"], cwd=str(BACKEND), env=backend_env)
        job.add(backend_proc)

        log(f"启动前端: {node} node_modules/vite/bin/vite.js")
        frontend_proc = subprocess.Popen([node, str(vite_js)], cwd=str(FRONTEND))
        job.add(frontend_proc)

        log("等待服务就绪...")
        backend_ok = wait_http_ready(f"http://127.0.0.1:{BACKEND_PORT}/api/auth/me", timeout=30)
        frontend_ok = wait_http_ready(f"http://127.0.0.1:{FRONTEND_PORT}/", timeout=30)
        if not backend_ok or not frontend_ok:
            log(f"[错误] 服务启动失败（backend={backend_ok}, frontend={frontend_ok}），请查看上方日志")
            return 1

        log("")
        log("=" * 60)
        log(" 飞花令本地测试环境已启动")
        log(f"   前端页面: http://127.0.0.1:{FRONTEND_PORT}")
        log(f"   后端接口: http://127.0.0.1:{BACKEND_PORT}")
        log("   提示: 同一浏览器可用不同标签页分别登录两个账号（登录态按标签页隔离）")
        log("   提示: 关闭本窗口（或按 Ctrl+C）即可停止前端与后端全部服务")
        log("=" * 60)
        log("")

        while True:
            if backend_proc.poll() is not None:
                log(f"[退出] 后端进程已退出（code={backend_proc.returncode}），正在停止前端...")
                return 1
            if frontend_proc.poll() is not None:
                log(f"[退出] 前端进程已退出（code={frontend_proc.returncode}），正在停止后端...")
                return 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        log("\n收到中断信号，正在停止所有服务...")
        return 0
    finally:
        terminate(frontend_proc)
        terminate(backend_proc)
        job.close()  # 关闭 Job 句柄：确保任何遗留子进程被操作系统终止
        log("前端与后端服务已全部停止")


if __name__ == "__main__":
    sys.exit(main())
