import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
DATA_DIR = BASE_DIR / "data"

load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-jwt-secret-change-me")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(days=int(os.environ.get("JWT_ACCESS_TOKEN_DAYS", "7")))
    JWT_TOKEN_LOCATION = ["headers"]
    JWT_ERROR_MESSAGE_KEY = "message"

    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or (
        "sqlite:///" + (DATA_DIR / "feihualing.db").as_posix()
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"check_same_thread": False, "timeout": 15},
    }

    CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "*")

    # 用户规则
    USERNAME_MIN_LEN = 2
    USERNAME_MAX_LEN = 30
    PASSWORD_MIN_LEN = 8
    PASSWORD_MAX_LEN = 64

    # 房间规则
    ROOM_NAME_MIN_LEN = 2
    ROOM_NAME_MAX_LEN = 30
    TIMEOUT_MIN_SECONDS = 30
    TIMEOUT_MAX_SECONDS = 120
    TIMEOUT_DEFAULT_SECONDS = 60

    # 令字规则：出现在不少于该句数的汉字为合法令字（随机模式从可玩令字中随机抽取）
    KEYWORD_PLAYABLE_MIN_LINES = int(os.environ.get("KEYWORD_PLAYABLE_MIN_LINES", "20"))

    # 提交限制
    MAX_SUBMIT_RAW_CHARS = 100
    MAX_SUBMIT_HANZI = 50

    # 超时扫描
    SWEEPER_ENABLED = _env_bool("SWEEPER_ENABLED", True)
    SWEEPER_INTERVAL_SECONDS = float(os.environ.get("SWEEPER_INTERVAL_SECONDS", "0.5"))

    # 人机对战：机器人自动落子调度（测试中可关闭，直接调用 perform_bot_move）
    BOT_AUTO_MOVE_ENABLED = _env_bool("BOT_AUTO_MOVE_ENABLED", True)
    BOT_MOVE_DELAY_RANGE = (
        float(os.environ.get("BOT_MOVE_DELAY_MIN", "1.5")),
        float(os.environ.get("BOT_MOVE_DELAY_MAX", "4.0")),
    )

    # 等待房间成员 Socket 断线后的宽限清理时间（秒）
    DISCONNECT_ROOM_GRACE_SECONDS = float(os.environ.get("DISCONNECT_ROOM_GRACE_SECONDS", "15"))

    # 用户自定义头像：本地存储目录与大小上限（默认 2MB）
    AVATAR_UPLOAD_DIR = os.environ.get("AVATAR_UPLOAD_DIR") or str(DATA_DIR / "avatars")
    AVATAR_MAX_BYTES = int(os.environ.get("AVATAR_MAX_BYTES", str(2 * 1024 * 1024)))

    SOCKETIO_ASYNC_MODE = os.environ.get("SOCKETIO_ASYNC_MODE", "gevent")
