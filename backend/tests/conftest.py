import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.utils.clock import reset_now_provider, set_now_provider  # noqa: E402


class FakeClock:
    """可注入的假时钟（naive UTC）。"""

    def __init__(self, start: datetime = None):
        self.current = start or datetime(2026, 1, 1, 12, 0, 0)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> datetime:
        self.current = self.current + timedelta(seconds=seconds)
        return self.current

    def set(self, dt: datetime) -> None:
        self.current = dt


@pytest.fixture()
def app(tmp_path):
    db_path = tmp_path / "feihualing_test.db"
    application = create_app(config_overrides={
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}",
        "SOCKETIO_ASYNC_MODE": "threading",
        "SWEEPER_ENABLED": False,
        "SECRET_KEY": "test-secret",
        "JWT_SECRET_KEY": "test-jwt-secret-key-with-at-least-32-bytes-length",
        "KEYWORD_PLAYABLE_MIN_LINES": 3,
        "BOT_AUTO_MOVE_ENABLED": False,
        "DISCONNECT_ROOM_GRACE_SECONDS": 0.05,
        "AVATAR_UPLOAD_DIR": str(tmp_path / "avatars"),
    })
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def clock():
    fake = FakeClock()
    set_now_provider(fake)
    yield fake
    reset_now_provider()


@pytest.fixture()
def env(app, client, clock):
    """完整对局测试环境：种子诗词 + 两名玩家（alice=host, bob=guest）+ 假时钟。"""
    from tests.helpers import create_two_players, seed_poems

    seed_poems(app)
    players = create_two_players(client)
    return {"app": app, "client": client, "clock": clock, "players": players}


@pytest.fixture()
def events(monkeypatch):
    """记录 socketio.emit 的全部广播（测试事件次数与载荷）。"""
    from app.extensions import socketio

    recorded = []
    original_emit = socketio.emit

    def recorder(event, *args, **kwargs):
        recorded.append((event, args[0] if args else kwargs.get("data"), kwargs.get("room")))
        return None

    monkeypatch.setattr(socketio, "emit", recorder)
    yield recorded
    monkeypatch.setattr(socketio, "emit", original_emit)
