"""飞花令用户管理脚本（命令行向导交互模式）。

功能：
    1. 查询用户列表（含 ID、用户名、类型、状态、头像、注册时间）
    2. 添加用户（校验用户名与密码规则，密码使用 werkzeug 哈希存储）
    3. 删除用户（二次确认；存在对局/房间/错题等关联数据时一并清理并提示）
    4. 修改用户密码（使该用户旧登录令牌失效）

用法（在 backend 目录下执行）：
    Windows: .venv\\Scripts\\python.exe scripts\\manage_users.py
    Linux:   .venv/bin/python scripts/manage_users.py
"""
import getpass
import sys
import unicodedata
from datetime import timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:  # Windows 控制台中文输出
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

from sqlalchemy import or_  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from app.errors.codes import Err  # noqa: E402
from app.errors.exceptions import APIError  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    Game,
    GameMove,
    GamePlayer,
    GameRoom,
    IdempotencyRecord,
    Mistake,
    Poem,
    User,
)
from app.services import user_service  # noqa: E402
from app.utils.clock import utcnow  # noqa: E402
from app.utils.validators import validate_password, validate_username  # noqa: E402

MENU_TEXT = """
========================================
          飞花令 · 用户管理工具
========================================
  1. 查询用户列表
  2. 添加用户
  3. 删除用户
  4. 修改用户密码
  0. 退出
========================================
"""


def build_app():
    """创建应用实例（关闭后台扫描器，使用与主程序相同的数据库配置）。"""
    from app import create_app

    return create_app(config_overrides={
        "SWEEPER_ENABLED": False,
        "SOCKETIO_ASYNC_MODE": "threading",
    })


# ---------- 数据操作 ----------

def query_users() -> List[User]:
    return db.session.query(User).order_by(User.id.asc()).all()


def find_user(identifier: str) -> Optional[User]:
    """按用户名或数字 ID 查找用户（优先匹配用户名）。"""
    ident = (identifier or "").strip()
    if not ident:
        return None
    user = db.session.query(User).filter_by(username=ident).first()
    if user is not None:
        return user
    if ident.isdigit():
        return db.session.get(User, int(ident))
    return None


def create_user(username: str, password: str) -> User:
    cleaned = validate_username(username)
    validate_password(password)
    if db.session.query(User.id).filter_by(username=cleaned).first() is not None:
        raise APIError(Err.USERNAME_TAKEN)
    now = utcnow()
    user = User(
        username=cleaned,
        password_hash=generate_password_hash(password),
        token_version=1,
        is_active=True,
        is_bot=False,
        created_at=now,
        updated_at=now,
    )
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise APIError(Err.USERNAME_TAKEN)
    return user


def update_user_password(user: User, new_password: str) -> None:
    validate_password(new_password)
    user.password_hash = generate_password_hash(new_password)
    user.token_version = (user.token_version or 1) + 1  # 使旧 JWT 失效
    user.updated_at = utcnow()
    db.session.commit()


def get_user_related_counts(uid: int) -> Dict[str, Any]:
    """统计删除用户时需要处理的关联数据。"""
    game_ids = [
        gid for (gid,) in db.session.query(Game.id).filter(or_(
            Game.player1_id == uid,
            Game.player2_id == uid,
            Game.current_player_id == uid,
            Game.winner_id == uid,
            Game.loser_id == uid,
        )).all()
    ]
    room_ids = [
        rid for (rid,) in db.session.query(GameRoom.id)
        .filter(GameRoom.host_id == uid).all()
    ]

    move_filter = [GameMove.player_id == uid]
    mistake_filter = [Mistake.user_id == uid]
    idem_filter = [IdempotencyRecord.user_id == uid]
    player_filter = [GamePlayer.user_id == uid]
    if game_ids:
        move_filter.append(GameMove.game_id.in_(game_ids))
        mistake_filter.append(Mistake.game_id.in_(game_ids))
        idem_filter.append(IdempotencyRecord.game_id.in_(game_ids))
    if room_ids:
        player_filter.append(GamePlayer.room_id.in_(room_ids))

    return {
        "games": len(game_ids),
        "moves": db.session.query(GameMove.id).filter(or_(*move_filter)).count(),
        "mistakes": db.session.query(Mistake.id).filter(or_(*mistake_filter)).count(),
        "rooms": len(room_ids),
        "room_members": db.session.query(GamePlayer.id).filter(or_(*player_filter)).count(),
        "idempotency": db.session.query(IdempotencyRecord.id).filter(or_(*idem_filter)).count(),
        "poems": db.session.query(Poem.id).filter(Poem.created_by_id == uid).count(),
        "game_ids": game_ids,
        "room_ids": room_ids,
    }


def delete_user_account(user: User) -> Dict[str, Any]:
    """删除用户及其关联数据（对局/行动/错题/房间/幂等记录），投稿诗词保留并解除归属。"""
    uid = user.id
    username = user.username
    avatar_filename = user.avatar_filename
    counts = get_user_related_counts(uid)
    game_ids: List[int] = counts.pop("game_ids")
    room_ids: List[int] = counts.pop("room_ids")

    mistake_filter = [Mistake.user_id == uid]
    move_filter = [GameMove.player_id == uid]
    idem_filter = [IdempotencyRecord.user_id == uid]
    player_filter = [GamePlayer.user_id == uid]
    if game_ids:
        mistake_filter.append(Mistake.game_id.in_(game_ids))
        move_filter.append(GameMove.game_id.in_(game_ids))
        idem_filter.append(IdempotencyRecord.game_id.in_(game_ids))
    if room_ids:
        player_filter.append(GamePlayer.room_id.in_(room_ids))

    try:
        db.session.query(Mistake).filter(or_(*mistake_filter)).delete(synchronize_session=False)
        db.session.query(GameMove).filter(or_(*move_filter)).delete(synchronize_session=False)
        db.session.query(IdempotencyRecord).filter(or_(*idem_filter)).delete(
            synchronize_session=False)
        if game_ids:
            db.session.query(Game).filter(Game.id.in_(game_ids)).delete(synchronize_session=False)
        db.session.query(GamePlayer).filter(or_(*player_filter)).delete(synchronize_session=False)
        if room_ids:
            db.session.query(GameRoom).filter(GameRoom.id.in_(room_ids)).delete(
                synchronize_session=False)
        if counts["poems"]:
            db.session.query(Poem).filter(Poem.created_by_id == uid).update(
                {Poem.created_by_id: None}, synchronize_session=False)
        db.session.query(User).filter(User.id == uid).delete(synchronize_session=False)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    if avatar_filename:
        user_service._remove_avatar_file(avatar_filename)
    db.session.remove()
    return {"username": username, **counts}


# ---------- 列表展示 ----------

def _display_width(text: Any) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def _pad(text: Any, width: int, align: str = "left") -> str:
    s = str(text)
    gap = max(0, width - _display_width(s))
    return (" " * gap + s) if align == "right" else (s + " " * gap)


def _fmt_time(dt) -> str:
    if dt is None:
        return "-"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%Y-%m-%d %H:%M")


def render_user_list(users: List[User]) -> str:
    if not users:
        return "暂无用户。"
    bots = sum(1 for u in users if u.is_bot)
    humans = len(users) - bots
    rows = []
    for u in users:
        rows.append([
            str(u.id),
            u.username,
            "机器人" if u.is_bot else "普通",
            "停用" if not u.is_active else "正常",
            "自定义" if u.avatar_filename else "默认",
            _fmt_time(u.created_at),
        ])
    headers = ["ID", "用户名", "类型", "状态", "头像", "注册时间"]
    widths = [
        max(_display_width(headers[i]), max(_display_width(r[i]) for r in rows))
        for i in range(len(headers))
    ]
    lines = [
        f"共 {len(users)} 个用户（普通 {humans}，机器人 {bots}）",
        "  ".join(_pad(headers[i], widths[i]) for i in range(len(headers))),
        "  ".join("-" * widths[i] for i in range(len(headers))),
    ]
    for r in rows:
        lines.append("  ".join(_pad(r[i], widths[i]) for i in range(len(headers))))
    return "\n".join(lines)


# ---------- 交互辅助 ----------

def _ask(reader: Callable[[str], str], prompt: str) -> Optional[str]:
    try:
        return reader(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _read_password(reader: Callable[[str], str], prompt: str) -> Optional[str]:
    try:
        value = reader(prompt)
    except (EOFError, KeyboardInterrupt):
        print()
        return None
    return None if value is None else value


def _read_new_password(password_func: Callable[[str], str], printer: Callable[[str], None]):
    """循环读取并校验新密码（两次一致），返回密码；取消返回 None。"""
    while True:
        password = _read_password(password_func, "密码（8~64 位，含字母与数字，留空取消）：")
        if password is None:
            printer("已取消。")
            return None
        if password == "":
            printer("已取消。")
            return None
        try:
            validate_password(password)
        except APIError as exc:
            printer(f"[错误] {exc.message}")
            continue
        confirm = _read_password(password_func, "确认密码：")
        if confirm is None:
            printer("已取消。")
            return None
        if confirm != password:
            printer("[错误] 两次输入的密码不一致，请重试。")
            continue
        return password


# ---------- 向导动作 ----------

def _action_list(printer: Callable[[str], None]) -> None:
    printer("")
    printer(render_user_list(query_users()))


def _action_add(reader, password_func, printer) -> None:
    printer("\n--- 添加用户 ---")
    while True:
        raw = _ask(reader, "用户名（2~30 位，中文/英文/数字/下划线，留空取消）：")
        if raw is None:
            return
        if not raw:
            printer("已取消。")
            return
        try:
            username = validate_username(raw)
        except APIError as exc:
            printer(f"[错误] {exc.message}")
            continue
        if db.session.query(User.id).filter_by(username=username).first() is not None:
            printer(f"[错误] 用户名「{username}」已存在，请重新输入。")
            continue
        break
    password = _read_new_password(password_func, printer)
    if password is None:
        return
    try:
        user = create_user(username, password)
    except APIError as exc:
        printer(f"[错误] {exc.message}")
        return
    printer(f"用户「{user.username}」添加成功（ID：{user.id}）。")
    db.session.remove()


def _action_delete(reader, printer) -> None:
    printer("\n--- 删除用户 ---")
    ident = _ask(reader, "请输入要删除的用户名或 ID（留空取消）：")
    if ident is None:
        return
    if not ident:
        printer("已取消。")
        return
    user = find_user(ident)
    if user is None:
        printer(f"[错误] 未找到用户：{ident}")
        return
    counts = get_user_related_counts(user.id)
    user_type = "机器人" if user.is_bot else "普通用户"
    status = "停用" if not user.is_active else "正常"
    printer(f"目标用户：{user.username}（ID：{user.id}，{user_type}，{status}）")
    printer(
        f"关联数据：对局 {counts['games']} 局，行动记录 {counts['moves']} 条，"
        f"错题 {counts['mistakes']} 条，等待房间 {counts['rooms']} 间，"
        f"投稿诗词 {counts['poems']} 首。"
    )
    related = any(counts[k] > 0 for k in ("games", "moves", "mistakes", "rooms", "room_members"))
    if related:
        prompt = "删除用户将同时删除其关联的对局、房间、错题等记录且不可恢复。输入 y 确认删除："
    else:
        prompt = f"确认删除用户「{user.username}」？输入 y 确认："
    confirm = _ask(reader, prompt)
    if confirm is None:
        return
    if confirm.lower() not in ("y", "yes", "是"):
        printer("已取消。")
        return
    try:
        result = delete_user_account(user)
    except Exception as exc:  # noqa: BLE001
        printer(f"[错误] 删除失败：{exc}")
        return
    printer(f"用户「{result['username']}」已删除。")
    if result["games"] or result["moves"] or result["mistakes"] or result["rooms"]:
        printer(
            f"已同时清理：对局 {result['games']} 局、行动记录 {result['moves']} 条、"
            f"错题 {result['mistakes']} 条、等待房间 {result['rooms']} 间。"
        )
    if result["poems"]:
        printer(f"该用户的 {result['poems']} 首投稿诗词已保留在题库中（归属已解除）。")


def _action_change_password(reader, password_func, printer) -> None:
    printer("\n--- 修改用户密码 ---")
    ident = _ask(reader, "请输入用户名或 ID（留空取消）：")
    if ident is None:
        return
    if not ident:
        printer("已取消。")
        return
    user = find_user(ident)
    if user is None:
        printer(f"[错误] 未找到用户：{ident}")
        return
    user_type = "机器人" if user.is_bot else "普通用户"
    printer(f"目标用户：{user.username}（ID：{user.id}，{user_type}）")
    password = _read_new_password(password_func, printer)
    if password is None:
        return
    try:
        update_user_password(user, password)
    except APIError as exc:
        printer(f"[错误] {exc.message}")
        return
    printer(f"用户「{user.username}」密码已修改，旧登录令牌已失效。")
    db.session.remove()


# ---------- 主向导 ----------

def run_wizard(
    app=None,
    input_func: Optional[Callable[[str], str]] = None,
    password_func: Optional[Callable[[str], str]] = None,
    printer: Callable[[str], None] = print,
) -> None:
    reader = input_func or input
    pwd_reader = password_func or getpass.getpass
    if app is None:
        app = build_app()
    with app.app_context():
        printer(MENU_TEXT)
        while True:
            try:
                choice = reader("请选择操作 [0-4]：").strip()
            except (EOFError, KeyboardInterrupt):
                printer("\n已退出。")
                break
            if choice in ("0", "q", "Q", "quit", "exit"):
                printer("已退出。")
                break
            if choice == "1":
                _action_list(printer)
            elif choice == "2":
                _action_add(reader, pwd_reader, printer)
            elif choice == "3":
                _action_delete(reader, printer)
            elif choice == "4":
                _action_change_password(reader, pwd_reader, printer)
            else:
                printer("无效选择，请输入 0~4 的数字。")
            printer("")
        db.session.remove()


def main() -> None:
    run_wizard()


if __name__ == "__main__":
    main()
