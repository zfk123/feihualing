# 部署文档（DEPLOYMENT）

目标：把「飞花令在线对战小游戏」部署到 Linux 服务器（以 Ubuntu 22.04/24.04 为例），
前后端同域经 Nginx 反向代理，HTTPS + WebSocket 正常可用。

配套模板与脚本（位于仓库 `deploy/`）：
- `deploy/gunicorn.conf.py` — Gunicorn（gevent worker，单进程）
- `deploy/feihualing.service` — systemd 服务（依赖本机 `mysql.service`）
- `deploy/nginx.conf` — Nginx 站点配置（静态资源 + /api + /socket.io WebSocket Upgrade + HTTPS）
- `deploy/.env.production.example` — 生产环境变量示例
- `deploy/init_mysql.sql` — 创建 `feihualing` 数据库（utf8mb4）与账号授权
- `deploy/migrate_sqlite_to_mysql.py`（及 `.sh` / `.bat` 包装）— SQLite → MySQL 数据迁移脚本
- `deploy/README.md` — 迁移脚本详细说明

## 1. 环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.11+（开发环境 3.12） | 后端 |
| MySQL | 8.0+（本机验证 8.4.9） | 业务数据库（InnoDB / utf8mb4）；需 `mysql`/`mysqldump` 客户端用于备份 |
| Node.js / npm | 20+（开发环境 26 / 11） | 仅构建前端时使用 |
| Nginx | 1.18+ | 反向代理 + HTTPS + WebSocket |
| SQLite | 3.x（可选） | 仅离线构建诗词数据时的暂存库；生产库为 MySQL |
| Git | 任意近版 | 拉取代码与诗词数据 |
| certbot | 可选 | Let's Encrypt 证书 |

## 2. 目录规划

```
/opt/feihualing/
├── backend/          # 后端 + 数据 + 虚拟环境 + .env
├── frontend/         # 前端源码与 dist 构建产物
├── deploy/           # 部署模板、MySQL 初始化 SQL 与 SQLite → MySQL 迁移脚本
└── docs/
```
运行用户：`feihualing`（`sudo useradd -r -m -d /opt/feihualing -s /usr/sbin/nologin feihualing`，或按需调整家目录），确保对 `backend/data` 有读写权限（头像上传目录 `backend/data/avatars/`）。

## 3. 获取代码

```bash
sudo mkdir -p /opt/feihualing && sudo chown $USER /opt/feihualing
# 将项目文件放入 /opt/feihualing（git clone 或 rsync 上传）
```

## 4. 后端部署

### 4.1 Python 环境与依赖

```bash
cd /opt/feihualing/backend
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```
（requirements.txt 已固定主要依赖版本，含 Flask-SocketIO + gevent + gunicorn + PyMySQL + cryptography。）

### 4.2 环境变量

```bash
cp /opt/feihualing/deploy/.env.production.example /opt/feihualing/backend/.env
# 编辑 .env：更换 SECRET_KEY / JWT_SECRET_KEY（至少 32 字节随机串）、
# 修改 DATABASE_URL 中的 MySQL 密码（与 init_mysql.sql 一致）、设置 CORS_ORIGINS 为你的域名
chmod 600 /opt/feihualing/backend/.env
```

关键变量：
- `SECRET_KEY` / `JWT_SECRET_KEY`：生产必须修改。
- `DATABASE_URL`：默认使用本地 MySQL `mysql+pymysql://feihualing:feihualing@127.0.0.1:3306/feihualing?charset=utf8mb4`；生产请改为强密码（与 `deploy/init_mysql.sql` 授权账号一致），使用其他主机/端口/库名时同步修改。
- `SOCKETIO_ASYNC_MODE=gevent`。
- `SWEEPER_ENABLED=1`：后台超时扫描线程（gunicorn 导入 `run:app` 时由应用工厂启动）；同时承担机器人账号定时清理。
- `BOT_CLEANUP_ENABLED=1`、`BOT_CLEANUP_INTERVAL_SECONDS=3600`、`BOT_INACTIVE_TTL_SECONDS=86400`、`BOT_CLEANUP_BATCH_SIZE=500`：控制不活跃孤儿机器人账号清理（默认每小时清理一次，保留 24 小时内活跃或仍有房间/对局/历史记录关联的账号）。
- `CORS_ORIGINS=https://你的域名`。

### 4.3 MySQL 初始化与表结构迁移

```bash
# 1) 安装并启动 MySQL 8（Ubuntu：sudo apt install mysql-server && sudo systemctl enable --now mysql）
# 2) 建库与账号授权：先按需修改 deploy/init_mysql.sql 中的密码，再用有权限账号执行
sudo mysql -u root -p < /opt/feihualing/deploy/init_mysql.sql

# 3) 确认 backend/.env 的 DATABASE_URL 与库名/账号/密码一致，然后建表或升级表结构
cd /opt/feihualing/backend
SWEEPER_ENABLED=0 .venv/bin/python -m flask --app run db upgrade
```

说明：
- 仓库已包含完整迁移链（`migrations/versions/`），全部兼容 MySQL 8 与 SQLite；新库执行 `db upgrade` 建全部 14 张表，后续版本升级同样执行 `db upgrade`（不清空用户与对局数据）。
- 数据库默认字符集必须为 `utf8mb4`（`init_mysql.sql` 已指定 `utf8mb4_unicode_ci`）；MySQL 严格模式下会校验列长度，模型与迁移已处理历史超长数据（`poem_lines.match_text` 放宽至 255）。
- MySQL 分支迁移遇到未命名外键时通过 inspector 查询实际约束名后删除；SQLite 的独立迁移连接逻辑仅用于 SQLite。
- 检索优化迁移：`f1a2b3c4d5e6` 为 `poem_lines` 增加 `(id, poem_id)` 覆盖索引；`a7b8c9d0e1f2` 为 `poems` 增加 `ft_poems_search (title, author, content) WITH PARSER ngram` 全文索引（SQLite 跳过）；`b8c9d0e1f2a3` 为 `game_rooms`/`games` 增加 `bot_difficulty` 列（机器人难度分级）。在 101 万作品规模下首次创建全文索引实测约 15 分钟（2GB buffer pool）；如需保持索引常驻内存并提升按令字聚合等检索速度，建议 MySQL `innodb_buffer_pool_size` 不低于 1GB（默认 128MB 会导致大索引随机 I/O 变慢）。
- CLI 命令时建议临时 `SWEEPER_ENABLED=0`，避免后台线程在命令行进程内空转。

### 4.4 诗词数据导入与 SQLite → MySQL 迁移

**方式 A：已有 SQLite 数据（如 `backend/data/feihualing.db`，推荐）**

```bash
cd /opt/feihualing
# 1) 停止后端写入后备份旧 SQLite，再拷贝/上传到服务器（如需）
# 2) 预览迁移计划（只读 SQLite，不连接 MySQL）
backend/.venv/bin/python deploy/migrate_sqlite_to_mysql.py --dry-run --sqlite backend/data/feihualing.db
# 3) 执行迁移（目标连接串默认读取 MYSQL_URL / DATABASE_URL / 本地默认 MySQL）
backend/.venv/bin/python deploy/migrate_sqlite_to_mysql.py --sqlite backend/data/feihualing.db
```

- 脚本会自动在 MySQL 建表（与最新模型/Alembic head 一致，含 `MEDIUMTEXT` 长正文字段与 `(keyword_id, poem_line_id)` 覆盖索引）、按外键顺序分批迁移 14 张表（保留主键 ID）、自动补齐 `ix_poem_lines_id_poem` 与 `ft_poems_search` ngram 全文索引、逐表核对行数并写入 `alembic_version`；合并 chinese-poetry 与 Poetry-1 后最终诗/词/曲数据约 7,894 万行（`poems` 1,012,503、`poem_lines` 11,376,746、`poem_sources` 1,242,361、`poem_line_keywords` 65,295,126），本机全量迁移实测约 55.3 分钟（3318.6 秒，不含后续增量迁移建全文索引的耗时；101 万作品建 ngram 全文索引约 15 分钟）。
- 若目标库已有业务数据且确认已备份，可加 `--overwrite` 清空后重新迁移；`--mysql-url` 可显式指定连接串；`--batch-size` 调整每批行数。
- 详细参数与故障排查见 `deploy/README.md`。

**方式 B：从原始 chinese-poetry 数据全新构建（无旧 SQLite 数据时）**

数据采集/清洗脚本仍以 SQLite 作为离线暂存库（脚本内使用 SQLite 连接与方言 SQL），只检出并导入 chinese-poetry 中的诗、词、曲数据集（全唐诗、全宋诗、全宋词、唐诗三百首、宋词三百首、御定全唐詩、五代诗词、元曲、诗经、楚辞、曹操诗集、纳兰性德、水墨唐诗等；蒙学、四书五经、论语、幽梦影等非诗/词/曲文集不纳入），完整流程为：构建 SQLite 暂存库 → 迁移到 MySQL：

```bash
cd /opt/feihualing/backend
# 1) 临时指向 SQLite 暂存库并建表（新文件）
export DATABASE_URL="sqlite:////opt/feihualing/backend/data/feihualing.db"
SWEEPER_ENABLED=0 .venv/bin/python -m flask --app run db upgrade

# 2) 采集与清洗（全部幂等，可重复执行）
.venv/bin/python scripts/download_poetry.py            # 稀疏克隆 chinese-poetry 诗/词/曲原始数据 → data/raw/ + manifest
.venv/bin/python scripts/import_poetry.py              # 解析导入 poems / poem_sources
.venv/bin/python scripts/download_poetry1.py           # 浅克隆 xu-520/Poetry-1 CSV → data/raw/poetry-1/ + poetry1_manifest.json
.venv/bin/python scripts/import_poetry1.py             # Poetry-1 去重导入（简繁归一正文指纹，合并重复来源）
.venv/bin/python scripts/normalize_poems.py            # 规范化正文
.venv/bin/python scripts/split_poem_lines.py           # 拆分诗句
.venv/bin/python scripts/build_keyword_index.py        # 令字索引（约 6,529 万条关联）
.venv/bin/python scripts/validate_poetry.py            # 质量检查 → data/reports/validation_report_*.json
.venv/bin/python scripts/generate_import_report.py     # 导入报告 → data/reports/import_report_*.{json,md}
# 可选：维基文库低频抽样核验（少量抽样、默认间隔 2.5s、遵守站点限流）
.venv/bin/python scripts/verify_with_wikisource.py --limit 8

# 3) 切回 MySQL 默认配置并把暂存库数据迁入 MySQL
unset DATABASE_URL
cd /opt/feihualing
backend/.venv/bin/python deploy/migrate_sqlite_to_mysql.py --sqlite backend/data/feihualing.db --overwrite
```

说明：
- 全量数据约 101.3 万作品、1,137.7 万诗句（SQLite 暂存库约 6.2 GB，迁移至 MySQL 约 7,894 万行），数据管道（下载、双源导入去重、规范化、拆句、令字索引、校验、报告）约 20~30 分钟，迁入 MySQL 约 55.3 分钟（视网络与磁盘）。
- Poetry-1 导入依赖 `opencc-python-reimplemented`（已包含在 requirements.txt），用于简繁归一正文去重；其上游 CSV 中有 7 行损坏记录（内容为空）会被跳过。
- `import_poetry.py` 等脚本检测到 `DATABASE_URL` 为 MySQL 时会提示临时切换 SQLite 暂存库（避免两千万级索引构建直接冲击线上库）。
- 迁移完成后 MySQL 中即为线上数据；SQLite 暂存文件可按需保留或删除。

## 5. 前端构建

```bash
cd /opt/feihualing/frontend
npm install
npm run build          # 产物在 frontend/dist
```
- 构建产物由 Nginx 直接托管（见 nginx.conf 的 root 指向 `frontend/dist`）。
- 开发联调时也可 `npm run dev`（Vite 代理 `/api`、`/socket.io` 到 127.0.0.1:5000）。

## 6. 运行后端：Gunicorn + Flask-SocketIO（gevent）

**异步模式选择**：Flask-SocketIO 使用 `async_mode='gevent'`（`eventlet` 与 Python 3.12 兼容性不佳）。
Gunicorn 必须使用 `gevent` worker，与 Flask-SocketIO 的 gevent 模式兼容：

```bash
cd /opt/feihualing/backend
.venv/bin/gunicorn -c /opt/feihualing/deploy/gunicorn.conf.py run:app
```
说明：
- `run.py` 首行执行 `gevent.monkey.patch_all()`；gunicorn 的 gevent worker 也会做 monkey patch，二者兼容。
- **workers=1**：`user_sids`（Socket.IO 连接映射）、分段锁、sweeper 均为进程内状态，假设单进程；数据库已迁移至 MySQL，不再受 SQLite 单写者限制，但多进程仍需引入 Redis message_queue 并改造状态共享（见 ARCHITECTURE.md §9）。单进程 gevent 可支撑本项目的并发规模。
- 后台超时扫描（sweeper）在应用工厂中按 `SWEEPER_ENABLED=1` 启动，gunicorn 导入 WSGI app 时同样生效。
- 不要把 5000 端口直接暴露公网，只监听 127.0.0.1，由 Nginx 反向代理。

## 7. systemd 服务

```bash
sudo cp /opt/feihualing/deploy/feihualing.service /etc/systemd/system/feihualing.service
# 按实际路径/用户检查该文件
sudo systemctl daemon-reload
sudo systemctl enable --now feihualing
sudo systemctl status feihualing
journalctl -u feihualing -f      # 查看后端日志
```

## 8. Nginx 反向代理 + WebSocket

```bash
sudo cp /opt/feihualing/deploy/nginx.conf /etc/nginx/sites-available/feihualing.conf
# 修改 server_name、证书路径、root 路径
sudo ln -s /etc/nginx/sites-available/feihualing.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```
要点（模板已包含）：
- `/` 使用 `try_files $uri $uri/ /index.html;` 支持 Vue Router history 路由刷新。
- `/api/` 反代到上游。
- `/socket.io/` 必须带 WebSocket Upgrade 头：
  ```nginx
  proxy_http_version 1.1;
  proxy_set_header Upgrade $http_upgrade;
  proxy_set_header Connection $connection_upgrade;   # map: upgrade / close
  proxy_read_timeout 3600s;
  ```
- 防火墙：`sudo ufw allow 80,443/tcp`；不要放开 5000。

## 9. HTTPS（Let's Encrypt）

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d feihualing.example.com
sudo certbot renew --dry-run         # 验证自动续期（systemd timer 默认已装）
```
certbot 会自动写入证书路径并配置 80→443 跳转；如手工部署，按 nginx.conf 中 ssl_certificate 路径填写。

## 10. 日志管理

- 后端：gunicorn 日志输出到 stdout/stderr，由 systemd journal 收集：
  `journalctl -u feihualing -f`，`journalctl -u feihualing --since "1 hour ago"`。
  如需落盘，可改为 `--log-file` 或在 service 中重定向，并配置 logrotate（示例）：
  ```
  /var/log/feihualing/*.log {
      daily
      rotate 14
      compress
      missingok
      notifempty
      copytruncate
  }
  ```
- Nginx：`/var/log/nginx/access.log`、`error.log`（系统自带 logrotate 已管理）。
- 应用层 LOG_LEVEL 由 `.env` 的 `LOG_LEVEL` 控制。

## 11. 数据库备份与恢复（MySQL）

全量逻辑备份（InnoDB 在线一致性快照，不锁表；包含表结构与数据）：
```bash
# 建议使用权限 600 的凭据文件，避免命令行明文密码
sudo -u feihualing tee /opt/feihualing/.my.cnf >/dev/null <<'EOF'
[client]
host=127.0.0.1
user=feihualing
password=请替换为强密码
default-character-set=utf8mb4
EOF
sudo chmod 600 /opt/feihualing/.my.cnf

# 定时任务示例：每天 03:20 备份，保留 14 天
sudo -u feihualing mkdir -p /opt/feihualing/backups
sudo -u feihualing crontab -e
20 3 * * * mysqldump --defaults-extra-file=/opt/feihualing/.my.cnf --single-transaction --routines --triggers --default-character-set=utf8mb4 feihualing | gzip > /opt/feihualing/backups/feihualing-$(date +\%F).sql.gz && find /opt/feihualing/backups -name 'feihualing-*.sql.gz' -mtime +14 -delete
```
恢复：
```bash
sudo systemctl stop feihualing
gunzip -c /opt/feihualing/backups/feihualing-YYYY-MM-DD.sql.gz | mysql --defaults-extra-file=/opt/feihualing/.my.cnf feihualing
sudo systemctl start feihualing
```
- 恢复前建议先备份当前 MySQL；若要恢复到全新空库，先按 §4.3 执行 `deploy/init_mysql.sql` 建库授权。
- 用户自定义头像为本地文件（`backend/data/avatars/`），需一并备份（如 `tar czf backups/avatars-$(date +%F).tar.gz backend/data/avatars`）。
- 诗词数据可由 `data/raw/` 与数据脚本重建后迁移，无需强制纳入备份（备份重点：用户、对局、错题、统计、投稿诗词）。
- 从旧 SQLite 迁移前，请先对旧 `backend/data/feihualing.db` 做文件备份。

## 12. 升级流程

```bash
cd /opt/feihualing && git pull（或覆盖新代码）
cd backend && .venv/bin/pip install -r requirements.txt
SWEEPER_ENABLED=0 .venv/bin/python -m flask --app run db upgrade   # 升级 MySQL 表结构（执行前先备份）
cd ../frontend && npm install && npm run build
sudo systemctl restart feihualing && sudo systemctl reload nginx
```

## 13. 常见问题

| 现象 | 排查 |
|---|---|
| 502 Bad Gateway | `systemctl status feihualing`；确认 gunicorn 监听 127.0.0.1:5000；看 journal 日志 |
| WebSocket 连接失败（降级为轮询） | 检查 Nginx `/socket.io/` 的 Upgrade/Connection 头与 `proxy_http_version 1.1` |
| 刷新 /games/1 等前端路由 404 | 检查 Nginx `try_files ... /index.html` |
| 无法连接 MySQL（2003 / 1045 / 1049） | 确认 MySQL 服务已启动（Linux `mysql.service` / Windows 服务 `MySQL84`）；核对 `.env` 的 `DATABASE_URL` 主机、端口、账号、密码、库名；是否已执行 `deploy/init_mysql.sql` |
| 字符集/中文乱码或建表失败 | 确认目标库为 `utf8mb4` / `utf8mb4_unicode_ci`；连接串带 `?charset=utf8mb4` |
| 表结构缺失或列长度不足 | 执行 `SWEEPER_ENABLED=0 .venv/bin/python -m flask --app run db upgrade` 升级表结构，或换空库后重新运行迁移脚本 |
| 迁移脚本提示「目标库已存在数据」 | 确认已完成备份后加 `--overwrite` 重新迁移 |
| 迁移脚本提示缺少 PyMySQL | 重新执行 `.venv/bin/pip install -r requirements.txt`（已固定 PyMySQL + cryptography） |
| 令字库为空、随机令字报错 | 尚未导入诗词数据：执行 §4.4（旧 SQLite 数据用 `deploy/migrate_sqlite_to_mysql.py` 迁入） |
| 倒计时与客户端不准 | 前端以服务器 `server_time_ms` 校准时钟偏移，确保服务器系统时间准确（NTP） |
| 定时器线程疑似未运行 | 确认 `.env` 中 `SWEEPER_ENABLED=1`；即使延迟/停止，提交与查询接口的惰性超时检查仍会正确判定 |

## 14. Windows 本地开发运行（参考）

```powershell
# 前置：安装并启动 MySQL 8（本机验证 8.4.9，服务名 MySQL84）
# 在仓库根目录初始化 MySQL 数据库与账号（按需先修改 deploy/init_mysql.sql 的密码）
cmd /c "mysql -u root -p < deploy\init_mysql.sql"

# 后端
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env                               # 默认 DATABASE_URL 即本地 MySQL
.venv\Scripts\python -m flask --app run db upgrade   # 建表（首次）

# 已有旧 SQLite 数据时，在仓库根目录迁入 MySQL（全量约 55.3 分钟）
.venv\Scripts\python ..\deploy\migrate_sqlite_to_mysql.py --dry-run
.venv\Scripts\python ..\deploy\migrate_sqlite_to_mysql.py

# 全新构建诗词数据时：临时设置 SQLite 暂存库后运行采集脚本，再迁入 MySQL（见 §4.4）
.venv\Scripts\python run.py                          # http://127.0.0.1:5000

# 前端（另开终端）
cd frontend
npm install
npm run dev                                          # http://127.0.0.1:5173
```
