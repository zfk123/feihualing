#!/usr/bin/env python3
"""SQLite -> MySQL 数据迁移脚本。

功能：
  1. 按最新模型在 MySQL 中创建表结构（等价于 Alembic head，并写入 alembic_version）；
  2. 按外键依赖顺序将 SQLite 中全部业务表数据分批写入 MySQL，保留主键 ID；
  3. 兼容旧版 SQLite（缺少新增列时使用目标表默认值；自动补齐 valid_text_key）；
  4. 迁移完成后逐表核对源/目标行数，并校验有效提交唯一性。

用法示例：
  python deploy/migrate_sqlite_to_mysql.py --dry-run
  python deploy/migrate_sqlite_to_mysql.py \
      --sqlite backend/data/feihualing.db \
      --mysql-url "mysql+pymysql://feihualing:feihualing@127.0.0.1:3306/feihualing?charset=utf8mb4"
  python deploy/migrate_sqlite_to_mysql.py --overwrite
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "feihualing.db"
DEFAULT_MYSQL_URL = "mysql+pymysql://feihualing:feihualing@127.0.0.1:3306/feihualing?charset=utf8mb4"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from app import models  # noqa: E402,F401
from app.extensions import db  # noqa: E402

try:
    import pymysql  # noqa: E402
except ImportError:  # pragma: no cover - 由 main 给出提示
    pymysql = None


def print_flush(*args, **kwargs):
    print(*args, **kwargs, flush=True)


def resolve_mysql_url(cli_url: str | None) -> str:
    if cli_url:
        return cli_url
    for env_name in ("MYSQL_URL", "DATABASE_URL"):
        value = os.environ.get(env_name)
        if value and value.startswith("mysql"):
            return value
    return DEFAULT_MYSQL_URL


def normalize_mysql_url(url_str: str):
    url = make_url(url_str)
    if not url.drivername.startswith("mysql"):
        raise SystemExit(f"错误：--mysql-url 必须是 MySQL 连接串，当前为 {url.drivername!r}")
    if url.drivername == "mysql":
        url = url.set(drivername="mysql+pymysql")
    if not url.database:
        raise SystemExit("错误：MySQL 连接串必须包含数据库名")
    return url


def mysql_connect_params(url, with_database: bool = True) -> dict:
    params = {
        "host": url.host or "127.0.0.1",
        "port": int(url.port or 3306),
        "user": url.username or "root",
        "password": url.password or "",
        "charset": "utf8mb4",
        "connect_timeout": 10,
        "autocommit": False,
    }
    if with_database:
        params["database"] = url.database
    unix_socket = url.query.get("unix_socket")
    if unix_socket:
        params.pop("host", None)
        params["unix_socket"] = unix_socket
    return params


def ensure_database_exists(url) -> None:
    """数据库不存在时自动创建（utf8mb4）；已存在则直接复用。"""
    try:
        conn = pymysql.connect(**mysql_connect_params(url, with_database=True))
        conn.close()
        return
    except pymysql.err.OperationalError as exc:
        if exc.args and exc.args[0] == 1049:  # Unknown database
            pass
        else:
            raise SystemExit(f"错误：无法连接 MySQL：{exc}") from exc

    admin = pymysql.connect(**mysql_connect_params(url, with_database=False))
    try:
        db_name = url.database.replace("`", "``")
        with admin.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        admin.commit()
        print_flush(f"已创建数据库 {url.database}（utf8mb4 / utf8mb4_unicode_ci）")
    except pymysql.MySQLError as exc:
        raise SystemExit(
            f"错误：数据库 {url.database} 不存在且自动创建失败：{exc}\n"
            "请先使用具有建库权限的账号执行 deploy/init_mysql.sql"
        ) from exc
    finally:
        admin.close()


def get_alembic_head() -> str:
    from alembic.config import Config as AlembicConfig
    from alembic.script import ScriptDirectory

    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    if len(heads) != 1:
        raise SystemExit(f"错误：Alembic 存在多个 head：{heads}")
    return heads[0]


def read_sqlite_columns(src: sqlite3.Connection, table_name: str) -> list[str]:
    rows = src.execute(f'PRAGMA table_info("{table_name}")').fetchall()
    return [row[1] for row in rows]


def make_converter(column: sa.Column):
    col_type = column.type
    if isinstance(col_type, sa.DateTime):
        def convert_datetime(value):
            if value is None or isinstance(value, datetime):
                return value
            text_value = str(value).strip()
            if not text_value:
                return None
            if text_value.endswith("Z"):
                text_value = text_value[:-1] + "+00:00"
            try:
                parsed = datetime.fromisoformat(text_value)
            except ValueError:
                return text_value
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
            return parsed

        return convert_datetime
    if isinstance(col_type, sa.Boolean):
        def convert_bool(value):
            if value is None:
                return None
            if isinstance(value, (bool, int)):
                return int(value)
            return 1 if str(value).strip().lower() in ("1", "true", "t", "yes", "on") else 0

        return convert_bool
    if isinstance(col_type, sa.Integer):
        def convert_int(value):
            return None if value is None else int(value)

        return convert_int
    return lambda value: value


def iter_sqlite_batches(
    src: sqlite3.Connection,
    table_name: str,
    columns: list[str],
    batch_size: int,
):
    """按主键 id 做 keyset 分页，避免大表 OFFSET 扫描。"""
    quoted_cols = ", ".join(f'"{col}"' for col in columns)
    quoted_table = f'"{table_name}"'
    if "id" in columns:
        id_idx = columns.index("id")
        last_id = None
        while True:
            if last_id is None:
                rows = src.execute(
                    f"SELECT {quoted_cols} FROM {quoted_table} ORDER BY \"id\" LIMIT ?",
                    (batch_size,),
                ).fetchall()
            else:
                rows = src.execute(
                    f"SELECT {quoted_cols} FROM {quoted_table} "
                    'WHERE "id" > ? ORDER BY "id" LIMIT ?',
                    (last_id, batch_size),
                ).fetchall()
            if not rows:
                break
            last_id = rows[-1][id_idx]
            yield rows
    else:
        # 兜底：无 id 列时使用 OFFSET 分页
        offset = 0
        while True:
            rows = src.execute(
                f"SELECT {quoted_cols} FROM {quoted_table} LIMIT ? OFFSET ?",
                (batch_size, offset),
            ).fetchall()
            if not rows:
                break
            offset += len(rows)
            yield rows


def inspect_source_tables(src: sqlite3.Connection, metadata: sa.MetaData) -> dict:
    source_tables = {
        row[0]
        for row in src.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    expected = {table.name for table in metadata.sorted_tables}
    plan = {}
    for table in metadata.sorted_tables:
        if table.name not in source_tables:
            plan[table.name] = {
                "exists": False,
                "count": 0,
                "columns": [],
                "missing_in_source": [col.name for col in table.columns],
                "ignored_in_source": [],
            }
            continue
        source_cols = read_sqlite_columns(src, table.name)
        target_cols = [col.name for col in table.columns]
        common = [name for name in target_cols if name in source_cols]
        missing_in_source = [name for name in target_cols if name not in source_cols]
        ignored_in_source = [name for name in source_cols if name not in target_cols]
        count = src.execute(f'SELECT COUNT(*) FROM "{table.name}"').fetchone()[0]
        plan[table.name] = {
            "exists": True,
            "count": count,
            "columns": common,
            "missing_in_source": missing_in_source,
            "ignored_in_source": ignored_in_source,
        }
    extra_tables = sorted(source_tables - expected - {"alembic_version"})
    return {"plan": plan, "extra_tables": extra_tables}


def validate_target_schema(engine: sa.Engine, metadata: sa.MetaData) -> bool:
    """检查目标库已有表结构；返回目标库是否已有任何业务表。"""
    inspector = sa.inspect(engine)
    existing_tables = set(inspector.get_table_names())
    has_any = bool(existing_tables & {table.name for table in metadata.sorted_tables})
    for table in metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_cols = {col["name"]: col for col in inspector.get_columns(table.name)}
        expected_cols = [col.name for col in table.columns]
        missing_cols = [name for name in expected_cols if name not in existing_cols]
        if missing_cols:
            raise SystemExit(
                f"错误：目标库表 {table.name} 缺少列 {', '.join(missing_cols)}。\n"
                "请先将 MySQL 表结构升级到最新版本（flask db upgrade），"
                "或使用全新的空数据库重新执行本脚本。"
            )
        for col in table.columns:
            if isinstance(col.type, sa.String) and col.type.length:
                existing_len = getattr(existing_cols[col.name]["type"], "length", None)
                if existing_len is not None and existing_len < col.type.length:
                    raise SystemExit(
                        f"错误：目标库表 {table.name}.{col.name} 长度为 {existing_len}，"
                        f"最新模型要求 {col.type.length}。\n"
                        "请先执行 flask db upgrade 升级表结构，"
                        "或使用全新的空数据库重新执行本脚本。"
                    )
            if isinstance(col.type, sa.Text):
                expected_name = type(col.type.dialect_impl(engine.dialect)).__name__.upper()
                existing_name = type(existing_cols[col.name]["type"]).__name__.upper()
                if expected_name == "MEDIUMTEXT" and existing_name == "TEXT":
                    raise SystemExit(
                        f"错误：目标库表 {table.name}.{col.name} 类型为 TEXT，"
                        "最新模型要求 MEDIUMTEXT。\n"
                        "请先执行 flask db upgrade 升级表结构，"
                        "或使用全新的空数据库重新执行本脚本。"
                    )
    return has_any


def check_database_charset(conn) -> None:
    cur = conn.cursor()
    try:
        cur.execute("SELECT @@character_set_database, @@collation_database")
        charset, collation = cur.fetchone()
    finally:
        cur.close()
    if not str(charset).lower().startswith("utf8mb4"):
        raise SystemExit(
            f"错误：目标数据库默认字符集为 {charset}（{collation}），需要 utf8mb4。\n"
            "请执行：ALTER DATABASE `库名` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
        )


def reset_target_tables(loader, metadata: sa.MetaData) -> None:
    with loader.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for table in reversed(metadata.sorted_tables):
            cur.execute(f"TRUNCATE TABLE `{table.name}`")
        cur.execute("SHOW TABLES LIKE 'alembic_version'")
        if cur.fetchone():
            cur.execute("DELETE FROM `alembic_version`")
    loader.commit()
    print_flush("已清空目标库业务表（--overwrite）")


def ensure_mysql_search_indexes(loader) -> None:
    """补齐不在 SQLAlchemy 模型中定义的 MySQL 专用检索索引。

    - poem_lines.ix_poem_lines_id_poem：按诗句 ID 反查作品 ID 的覆盖索引；
    - poems.ft_poems_search：title/author/content 的 ngram 全文索引（诗词库搜索加速）。
    """
    with loader.cursor() as cur:
        cur.execute("SHOW INDEX FROM `poem_lines`")
        has_line_index = any(row[2] == "ix_poem_lines_id_poem" for row in cur.fetchall())
        if not has_line_index:
            started = time.perf_counter()
            print_flush("正在创建 poem_lines 作品反查索引 ix_poem_lines_id_poem ...")
            cur.execute(
                "CREATE INDEX `ix_poem_lines_id_poem` ON `poem_lines` (`id`, `poem_id`)"
            )
            loader.commit()
            print_flush(f"索引 ix_poem_lines_id_poem 创建完成（{time.perf_counter() - started:.1f}s）")

        cur.execute("SHOW INDEX FROM `poems`")
        has_fulltext = any(row[2] == "ft_poems_search" for row in cur.fetchall())
        if not has_fulltext:
            started = time.perf_counter()
            print_flush("正在创建 poems ngram 全文索引 ft_poems_search（数据量大时需数分钟）...")
            cur.execute(
                "ALTER TABLE `poems` ADD FULLTEXT INDEX `ft_poems_search` "
                "(`title`, `author`, `content`) WITH PARSER ngram"
            )
            loader.commit()
            print_flush(f"索引 ft_poems_search 创建完成（{time.perf_counter() - started:.1f}s）")


def stamp_alembic_head(engine: sa.Engine, head: str) -> None:
    with engine.begin() as conn:
        conn.execute(sa.text("DROP TABLE IF EXISTS `alembic_version`"))
        conn.execute(sa.text(
            "CREATE TABLE `alembic_version` ("
            "`version_num` VARCHAR(32) NOT NULL, "
            "PRIMARY KEY (`version_num`)"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        ))
        conn.execute(
            sa.text("INSERT INTO `alembic_version` (`version_num`) VALUES (:rev)"),
            {"rev": head},
        )


def dry_run(sqlite_path: Path, metadata: sa.MetaData) -> int:
    if not sqlite_path.is_file():
        raise SystemExit(f"错误：SQLite 文件不存在：{sqlite_path}")
    src = sqlite3.connect(str(sqlite_path))
    try:
        src.execute("PRAGMA query_only = ON")
        src.execute("BEGIN")
        info = inspect_source_tables(src, metadata)
        alembic_version = None
        try:
            row = src.execute("SELECT version_num FROM alembic_version").fetchone()
            alembic_version = row[0] if row else None
        except sqlite3.Error:
            alembic_version = None
    finally:
        src.close()

    print_flush(f"SQLite 源文件：{sqlite_path}（{sqlite_path.stat().st_size / 1024 / 1024:.1f} MB）")
    print_flush(f"SQLite 迁移版本：{alembic_version or '未知'}")
    print_flush(f"计划迁移 {len(info['plan'])} 张表：")
    total = 0
    for table in metadata.sorted_tables:
        item = info["plan"][table.name]
        total += item["count"]
        note = ""
        if not item["exists"]:
            note = "（源库无此表，将创建空表）"
        elif item["missing_in_source"]:
            note = f"（源库缺少列：{', '.join(item['missing_in_source'])}）"
        if item["ignored_in_source"]:
            note += f"（忽略源库多余列：{', '.join(item['ignored_in_source'])}）"
        print_flush(f"  - {table.name:<20} {item['count']:>10} 行 {note}")
    if info["extra_tables"]:
        print_flush(f"忽略源库中模型未定义的表：{', '.join(info['extra_tables'])}")
    print_flush(f"合计：{total} 行（dry-run 未连接或修改 MySQL）")
    return 0


def migrate(args) -> int:
    sqlite_path = Path(args.sqlite).expanduser().resolve()
    if not sqlite_path.is_file():
        raise SystemExit(f"错误：SQLite 文件不存在：{sqlite_path}")
    metadata = db.metadata
    head = get_alembic_head()

    if args.dry_run:
        return dry_run(sqlite_path, metadata)

    if pymysql is None:
        raise SystemExit("错误：缺少 PyMySQL 依赖，请先执行 pip install -r backend/requirements.txt")

    mysql_url = normalize_mysql_url(resolve_mysql_url(args.mysql_url))
    if mysql_url.query.get("charset") not in (None, "", "utf8mb4"):
        print_flush("提示：连接字符集将强制使用 utf8mb4")

    ensure_database_exists(mysql_url)
    try:
        engine = sa.create_engine(
            mysql_url,
            pool_pre_ping=True,
            pool_recycle=3600,
            connect_args={"connect_timeout": 10},
        )
        with engine.connect() as conn:
            check_database_charset(conn.connection.dbapi_connection)
        has_data_tables = validate_target_schema(engine, metadata)
        if has_data_tables and not args.overwrite:
            existing_loader = pymysql.connect(**mysql_connect_params(mysql_url))
            try:
                with existing_loader.cursor() as cur:
                    non_empty = []
                    for table in metadata.sorted_tables:
                        cur.execute(f"SELECT COUNT(*) FROM `{table.name}`")
                        count = cur.fetchone()[0]
                        if count:
                            non_empty.append(f"{table.name}({count})")
            finally:
                existing_loader.close()
            if non_empty:
                raise SystemExit(
                    "错误：目标库已存在数据：" + ", ".join(non_empty) + "。\n"
                    "确认已备份后，可加 --overwrite 清空目标库业务表再迁移。"
                )
        metadata.create_all(engine)
    except SQLAlchemyError as exc:
        raise SystemExit(f"错误：初始化 MySQL 表结构失败：{exc}") from exc

    src = sqlite3.connect(str(sqlite_path))
    loader = None
    started = time.perf_counter()
    try:
        src.execute("PRAGMA query_only = ON")
        src.execute("BEGIN")
        info = inspect_source_tables(src, metadata)
        if info["extra_tables"]:
            print_flush(f"忽略源库中模型未定义的表：{', '.join(info['extra_tables'])}")

        loader = pymysql.connect(**mysql_connect_params(mysql_url))
        check_database_charset(loader)
        cur = loader.cursor()
        if args.overwrite:
            reset_target_tables(loader, metadata)
            cur = loader.cursor()

        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        cur.execute("SET UNIQUE_CHECKS = 0")
        loader.commit()

        source_counts: dict[str, int] = {}
        copied_counts: dict[str, int] = {}
        total_tables = len(metadata.sorted_tables)

        for index, table in enumerate(metadata.sorted_tables, start=1):
            item = info["plan"][table.name]
            source_counts[table.name] = item["count"]
            if not item["exists"] or item["count"] == 0:
                copied_counts[table.name] = 0
                print_flush(
                    f"[{index}/{total_tables}] {table.name:<20} 0 行"
                    + ("（源库无此表）" if not item["exists"] else "")
                )
                continue
            if item["missing_in_source"]:
                print_flush(
                    f"  ! {table.name} 源库缺少列 {', '.join(item['missing_in_source'])}，"
                    "将使用目标表默认值/NULL"
                )
            columns = item["columns"]
            if not columns:
                raise SystemExit(f"错误：表 {table.name} 在源库与目标库之间没有可迁移的同名列")

            table_by_name = {col.name: col for col in table.columns}
            converters = [make_converter(table_by_name[name]) for name in columns]
            quoted_cols = ", ".join(f"`{name}`" for name in columns)
            placeholders = ", ".join(["%s"] * len(columns))
            insert_sql = f"INSERT INTO `{table.name}` ({quoted_cols}) VALUES ({placeholders})"

            table_started = time.perf_counter()
            copied = 0
            last_report = 0
            for rows in iter_sqlite_batches(src, table.name, columns, args.batch_size):
                converted = [
                    tuple(conv(value) for conv, value in zip(converters, row))
                    for row in rows
                ]
                try:
                    cur.executemany(insert_sql, converted)
                    loader.commit()
                except pymysql.MySQLError as exc:
                    loader.rollback()
                    raise SystemExit(
                        f"错误：写入表 {table.name} 失败（已完成 {copied} 行）：{exc}\n"
                        "请修正后使用 --overwrite 重新执行。"
                    ) from exc
                copied += len(rows)
                if copied - last_report >= 500_000:
                    elapsed = time.perf_counter() - table_started
                    print_flush(
                        f"  ... {table.name} 已写入 {copied}/{item['count']} 行"
                        f"（{copied / max(elapsed, 0.001):.0f} 行/秒）"
                    )
                    last_report = copied
            copied_counts[table.name] = copied
            elapsed = time.perf_counter() - table_started
            print_flush(f"[{index}/{total_tables}] {table.name:<20} {copied:>10} 行（{elapsed:.1f}s）")

        # 旧库缺少 valid_text_key 或未回填时补齐（有效提交写入 matched_text）
        if "game_moves" in metadata.tables:
            gm_cols = {col.name for col in metadata.tables["game_moves"].columns}
            if {"valid_text_key", "is_valid", "matched_text"} <= gm_cols:
                with loader.cursor() as fix_cur:
                    fix_cur.execute(
                        "UPDATE `game_moves` SET `valid_text_key` = `matched_text` "
                        "WHERE `is_valid` = 1 AND `valid_text_key` IS NULL"
                    )
                loader.commit()

        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        cur.execute("SET UNIQUE_CHECKS = 1")
        loader.commit()
        cur.close()

        ensure_mysql_search_indexes(loader)

        # 逐表核对行数
        print_flush("正在校验迁移结果 ...")
        verify_errors: list[str] = []
        with loader.cursor() as verify_cur:
            for table in metadata.sorted_tables:
                verify_cur.execute(f"SELECT COUNT(*) FROM `{table.name}`")
                target_count = verify_cur.fetchone()[0]
                source_count = source_counts.get(table.name)
                copied_count = copied_counts.get(table.name)
                if target_count != source_count or copied_count != source_count:
                    verify_errors.append(
                        f"{table.name}: 源 {source_count} 行 / 已复制 {copied_count} 行 / 目标 {target_count} 行"
                    )
            if "game_moves" in metadata.tables:
                verify_cur.execute(
                    "SELECT COUNT(*) FROM ("
                    "SELECT `game_id`, `valid_text_key` FROM `game_moves` "
                    "WHERE `valid_text_key` IS NOT NULL "
                    "GROUP BY `game_id`, `valid_text_key` HAVING COUNT(*) > 1"
                    ") AS dup"
                )
                duplicates = verify_cur.fetchone()[0]
                if duplicates:
                    verify_errors.append(f"game_moves 存在 {duplicates} 组重复的有效提交 (game_id, valid_text_key)")
            for table in metadata.sorted_tables:
                verify_cur.execute(f"ANALYZE TABLE `{table.name}`")
                verify_cur.fetchall()
        loader.commit()
    finally:
        if loader is not None:
            try:
                with loader.cursor() as cur:
                    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
                    cur.execute("SET UNIQUE_CHECKS = 1")
                    loader.commit()
            except pymysql.MySQLError:
                pass
            loader.close()
        src.close()

    if verify_errors:
        raise SystemExit("校验失败：\n  - " + "\n  - ".join(verify_errors))

    try:
        stamp_alembic_head(engine, head)
        engine.dispose()
    except SQLAlchemyError as exc:
        raise SystemExit(f"错误：写入 alembic_version 失败：{exc}") from exc

    total_rows = sum(source_counts.values())
    print_flush(f"校验通过：{len(metadata.sorted_tables)} 张表、{total_rows} 行数据一致")
    print_flush(f"已写入 alembic_version：{head}")
    print_flush(f"迁移完成，用时 {time.perf_counter() - started:.1f} 秒")
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="将飞花令 SQLite 数据库迁入 MySQL（建表 + 分批迁移数据 + 行数校验）"
    )
    parser.add_argument(
        "--sqlite",
        default=str(DEFAULT_SQLITE_PATH),
        help=f"源 SQLite 文件路径（默认：{DEFAULT_SQLITE_PATH}）",
    )
    parser.add_argument(
        "--mysql-url",
        default=None,
        help=(
            "目标 MySQL 连接串；默认依次读取环境变量 MYSQL_URL、MySQL 形式的 DATABASE_URL，"
            f"否则使用 {DEFAULT_MYSQL_URL}"
        ),
    )
    parser.add_argument("--batch-size", type=int, default=2000, help="每批写入行数（默认 2000）")
    parser.add_argument("--overwrite", action="store_true", help="清空目标库已有业务表后重新迁移")
    parser.add_argument("--dry-run", action="store_true", help="仅检查 SQLite 并打印迁移计划，不连接 MySQL")
    args = parser.parse_args(argv)
    if args.batch_size <= 0:
        parser.error("--batch-size 必须为正整数")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        return migrate(args)
    except KeyboardInterrupt:
        print_flush("\n已取消")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
