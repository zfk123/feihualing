import re
import sqlite3

from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from flask_socketio import SocketIO
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine

db = SQLAlchemy()
migrate = Migrate()
jwt = JWTManager()
cors = CORS()
socketio = SocketIO()

# 需要在 SQLite 上以写事务（BEGIN IMMEDIATE）执行的语句类型
_SQLITE_WRITE_RE = re.compile(
    r"^\s*(?:--[^\n]*(?:\n|$)\s*|/\*.*?\*/\s*)*"
    r"(INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER|VACUUM|REINDEX|ATTACH|DETACH|"
    r"WITH|SAVEPOINT|RELEASE|PRAGMA)\b",
    re.IGNORECASE | re.DOTALL,
)


@event.listens_for(Engine, "connect")
def _sqlite_on_connect(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()
        # 自动提交模式：不隐式开启事务，由 _sqlite_begin_before_write 按需显式开启
        dbapi_connection.isolation_level = None


@event.listens_for(Engine, "begin")
def _sqlite_on_begin(conn):
    # 不在逻辑事务开始时发出 BEGIN：读语句在自动提交模式下各自执行、不持锁，
    # 首次写语句前再由 before_cursor_execute 发出 BEGIN IMMEDIATE。
    # 这样既避免纯读请求互相/与写者阻塞，也避免“先读后写”升级锁时的
    # SQLITE_BUSY_SNAPSHOT 冲突；写冲突由 busy_timeout + 业务分段锁处理。
    pass


@event.listens_for(Engine, "before_cursor_execute")
def _sqlite_begin_before_write(conn, cursor, statement, parameters, context, executemany):
    if conn.dialect.name != "sqlite":
        return
    raw = conn.connection.dbapi_connection
    if not isinstance(raw, sqlite3.Connection):
        return
    if raw.in_transaction:
        return
    if statement and _SQLITE_WRITE_RE.match(statement):
        cursor.execute("BEGIN IMMEDIATE")
