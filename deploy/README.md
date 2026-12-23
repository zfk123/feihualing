# SQLite → MySQL 迁移说明

本目录（`deploy/`）除 Linux 部署模板（Gunicorn / systemd / Nginx / 生产 env 示例）外，提供将「飞花令」从 SQLite 迁移到 MySQL 8 所需的初始化与数据迁移脚本。
应用运行期默认使用 MySQL（`mysql+pymysql://.../feihualing?charset=utf8mb4`），
SQLite 仅保留用于自动化测试与离线诗词数据构建暂存。

## 目录内容

| 文件 | 说明 |
|---|---|
| `init_mysql.sql` | 创建 `feihualing` 数据库（utf8mb4 / utf8mb4_unicode_ci）与应用账号授权 |
| `migrate_sqlite_to_mysql.py` | 数据迁移主脚本：建表（最新模型 / Alembic head）→ 分批迁移全部 14 张表 → 逐表行数校验 → 写入 `alembic_version` |
| `migrate_sqlite_to_mysql.bat` | Windows 包装脚本（优先使用 `backend\.venv` 中的 Python） |
| `migrate_sqlite_to_mysql.sh` | Linux/macOS 包装脚本（优先使用 `backend/.venv` 中的 Python） |

## 前置条件

1. MySQL 8.0+ 已安装并启动（本机验证版本：MySQL 8.4.9）。
2. 后端依赖已安装（`backend/requirements.txt` 已包含 `PyMySQL` 与 `cryptography`）：
   ```bash
   cd backend && .venv/Scripts/pip install -r requirements.txt   # Linux: .venv/bin/pip
   ```
3. 初始化数据库与账号（按需修改脚本中的密码，并使用具有建库/授权权限的账号执行）：
   ```bash
   mysql -u root -p < deploy/init_mysql.sql
   ```
   若使用已有数据库/账号，可跳过此步，只要目标库为 `utf8mb4` 且账号有全部表操作权限。

## 迁移步骤

在项目根目录执行（Windows 可用 `.bat`，Linux 用 `.sh` 或 python）：

```bash
# 1) 先停掉正在写入 SQLite 的后端服务，并备份旧库（可选但强烈建议）
cp backend/data/feihualing.db backend/data/feihualing.db.bak

# 2) 预览迁移计划（只读 SQLite，不连接/修改 MySQL）
python deploy/migrate_sqlite_to_mysql.py --dry-run

# 3) 执行迁移（默认连接 mysql+pymysql://feihualing:feihualing@127.0.0.1:3306/feihualing?charset=utf8mb4）
python deploy/migrate_sqlite_to_mysql.py

# 指定源文件与目标连接串
python deploy/migrate_sqlite_to_mysql.py \
  --sqlite /opt/feihualing/backend/data/feihualing.db \
  --mysql-url "mysql+pymysql://feihualing:强密码@127.0.0.1:3306/feihualing?charset=utf8mb4"
```

Windows 也可直接双击/运行：

```bat
deploy\migrate_sqlite_to_mysql.bat --dry-run
deploy\migrate_sqlite_to_mysql.bat
```

脚本行为：

- 自动创建不存在的目标数据库（需建库权限）；目标库已存在时复用并检查字符集必须为 `utf8mb4`。
- 按模型元数据创建全部表（与最新 Alembic head 结构一致），包含 `game_moves.valid_text_key` 唯一索引、放宽后的 `poem_lines.match_text VARCHAR(255)`、`poems.content / normalized_content` 的 `MEDIUMTEXT`（适配整卷长文超过 64KB 的情况）与 `poem_line_keywords (keyword_id, poem_line_id)` 覆盖索引；导入完成后自动补齐 `poem_lines.ix_poem_lines_id_poem (id, poem_id)` 覆盖索引与 `poems.ft_poems_search (title, author, content) WITH PARSER ngram` 全文索引。
- 按外键依赖顺序迁移 `users`、`game_rooms`、`game_players`、`games`、`game_moves`、`mistakes`、`keywords`、`poems`、`poem_lines`、`poem_line_keywords`、`poem_sources`、`revoked_tokens`、`idempotency_records`、`import_runs` 共 14 张表，保留原始主键 ID，分批提交（默认每批 2000 行）。
- 兼容旧版 SQLite 结构：源库缺少新增列（如 `avatar_filename`、`created_by_id`、`is_bot`、`valid_text_key`）时自动跳过并使用目标默认值，同时回填旧 `game_moves` 的 `valid_text_key = matched_text`。
- 迁移后逐表核对源/目标行数、校验 `(game_id, valid_text_key)` 无重复、刷新统计信息（`ANALYZE TABLE`），并写入 `alembic_version` 为当前 head。
- 完整数据（chinese-poetry + Poetry-1 去重合并后约 7,894 万行，其中 `poems` 1,012,503、`poem_lines` 11,376,746、`poem_sources` 1,242,361、`poem_line_keywords` 65,295,126 行）本机全量迁移耗时约 55.3 分钟（3318.6 秒）；导入完成后创建 `poem_lines.ix_poem_lines_id_poem` 与 `poems.ft_poems_search` ngram 全文索引（101 万作品、2GB buffer pool 实测约 15 分钟）。

常用参数：

| 参数 | 说明 |
|---|---|
| `--sqlite PATH` | 源 SQLite 文件，默认 `backend/data/feihualing.db` |
| `--mysql-url URL` | 目标连接串；未指定时依次读取环境变量 `MYSQL_URL`、MySQL 形式的 `DATABASE_URL`，否则使用本地默认连接串 |
| `--batch-size N` | 每批写入行数，默认 2000 |
| `--overwrite` | 目标库已有业务数据时先 `TRUNCATE` 全部业务表再重新迁移（**会清空目标库业务数据，执行前务必备份**） |
| `--dry-run` | 仅检查 SQLite 并打印各表行数与列兼容提示，不连接或修改 MySQL |

## 迁移后验证

```bash
# 1) 启动后端（默认即连接 MySQL）
cd backend && .venv/Scripts/python run.py

# 2) 检查表行数与版本
mysql -u feihualing -p feihualing -e "SELECT COUNT(*) FROM poems; SELECT COUNT(*) FROM poem_lines; SELECT * FROM alembic_version;"
```

预期（完整诗/词/曲数据，含 Poetry-1 去重合并）：`poems=1012503`、`poem_lines=11376746`、`poem_sources=1242361`、`poem_line_keywords=65295126`、`keywords=16756`（可玩 10360）、`alembic_version=b8c9d0e1f2a3`。

## 全新构建诗词数据时的流程

`backend/scripts/` 下的数据采集/清洗脚本仍以 SQLite 作为离线暂存库（避免两千万级索引构建直接冲击线上库），
采集 chinese-poetry 中的诗、词、曲数据集（蒙学/四书五经/论语/幽梦影等非诗、词、曲文集不纳入）及 xu-520/Poetry-1 CSV（按简繁归一正文去重合并），
完整流程为：SQLite 暂存库构建 → `deploy/migrate_sqlite_to_mysql.py` 迁入 MySQL。
详见 `docs/DEPLOYMENT.md` §4.4。

## 常见问题

| 现象 | 处理 |
|---|---|
| `Access denied` / `Unknown database` | 确认已执行 `init_mysql.sql`，且 `DATABASE_URL` 中账号密码、主机、数据库名一致 |
| `目标库表 xxx 缺少列` / `长度不足` / `类型为 TEXT，最新模型要求 MEDIUMTEXT` | 目标库是旧版本结构：先执行 `flask --app run db upgrade` 升级，或换用空库重新运行脚本 |
| `目标库已存在数据` | 确认已备份后加 `--overwrite` 重新迁移 |
| `Data too long for column` | 源库数据超出模型列长度/类型；请确认使用最新代码并已执行 `flask db upgrade`（最新模型已将 `poem_lines.match_text` 放宽至 255、`poems.content/normalized_content` 放宽至 MEDIUMTEXT） |
| 迁移中断 | 修正问题后加 `--overwrite` 重新执行（已清空并重导所有业务表） |
