# 部署文档（DEPLOYMENT）

目标：把「飞花令在线对战小游戏」部署到 Linux 服务器（以 Ubuntu 22.04/24.04 为例），
前后端同域经 Nginx 反向代理，HTTPS + WebSocket 正常可用。

配套模板（位于仓库 `deploy/`）：
- `deploy/gunicorn.conf.py` — Gunicorn（gevent worker，单进程）
- `deploy/feihualing.service` — systemd 服务
- `deploy/nginx.conf` — Nginx 站点配置（静态资源 + /api + /socket.io WebSocket Upgrade + HTTPS）
- `deploy/.env.production.example` — 生产环境变量示例

## 1. 环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.11+（开发环境 3.12） | 后端 |
| Node.js / npm | 20+（开发环境 26 / 11） | 仅构建前端时使用 |
| Nginx | 1.18+ | 反向代理 + HTTPS + WebSocket |
| SQLite | 3.x（含 `sqlite3` 命令行） | 数据库与备份 |
| Git | 任意近版 | 拉取代码与诗词数据 |
| certbot | 可选 | Let's Encrypt 证书 |

## 2. 目录规划

```
/opt/feihualing/
├── backend/          # 后端 + 数据 + 虚拟环境 + .env
├── frontend/         # 前端源码与 dist 构建产物
├── deploy/           # 部署模板
└── docs/
```
运行用户：`feihualing`（`sudo useradd -r -m -d /opt/feihualing -s /usr/sbin/nologin feihualing`，或按需调整家目录），确保对 `backend/data` 有读写权限。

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
（requirements.txt 已固定主要依赖版本，含 Flask-SocketIO + gevent + gunicorn。）

### 4.2 环境变量

```bash
cp /opt/feihualing/deploy/.env.production.example /opt/feihualing/backend/.env
# 编辑 .env：更换 SECRET_KEY / JWT_SECRET_KEY（至少 32 字节随机串）、设置 CORS_ORIGINS 为你的域名
chmod 600 /opt/feihualing/backend/.env
```

关键变量：
- `SECRET_KEY` / `JWT_SECRET_KEY`：生产必须修改。
- `DATABASE_URL`：默认 `sqlite:///<backend>/data/feihualing.db`。
- `SOCKETIO_ASYNC_MODE=gevent`。
- `SWEEPER_ENABLED=1`：后台超时扫描线程（gunicorn 导入 `run:app` 时由应用工厂启动）。
- `CORS_ORIGINS=https://你的域名`。

### 4.3 数据库初始化与迁移

```bash
cd /opt/feihualing/backend
SWEEPER_ENABLED=0 .venv/bin/python -m flask --app run db upgrade
```
说明：仓库已包含完整的初始迁移（`migrations/versions/`），新库执行 `db upgrade` 即建全部表；
后续版本升级同样执行 `db upgrade`（只增不删，不清空用户与对局数据）。
（CLI 命令时建议临时 `SWEEPER_ENABLED=0`，避免后台线程在命令行进程内空转。）

### 4.4 诗词数据导入

```bash
cd /opt/feihualing/backend
.venv/bin/python scripts/download_poetry.py            # 1) 稀疏克隆 chinese-poetry 原始数据 → data/raw/ + manifest
.venv/bin/python scripts/import_poetry.py              # 2) 解析导入 poems / poem_sources（幂等可重跑）
.venv/bin/python scripts/normalize_poems.py            # 3) 规范化正文
.venv/bin/python scripts/split_poem_lines.py           # 4) 拆分诗句
.venv/bin/python scripts/build_keyword_index.py        # 5) 令字索引（约 530 万条关联，十余秒）
.venv/bin/python scripts/validate_poetry.py            # 6) 质量检查 → data/reports/validation_report_*.json
.venv/bin/python scripts/generate_import_report.py     # 7) 导入报告 → data/reports/import_report_*.{json,md}
# 可选：维基文库低频抽样核验（少量抽样、默认间隔 2.5s、遵守站点限流）
.venv/bin/python scripts/verify_with_wikisource.py --limit 8
```
说明：
- 全部脚本幂等、可重复执行；中断后可重跑续行（按文件/作品粒度跳过已导入数据）。
- 全量数据约 9.1 万作品、97 万诗句，SQLite 约 450 MB，完整流程 2~5 分钟（视网络与磁盘）。
- 生产环境可将本机已有的 `backend/data/feihualing.db` 直接拷贝部署（`chmod 644`，属主 feihualing）。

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
- **workers=1**：`user_sids`（Socket.IO 连接映射）、分段锁、sweeper 均为单进程假设，SQLite 也是单写者。
  单进程 gevent 可支撑本项目的并发规模。若需多进程，需要引入 Redis message_queue 并改造状态共享（见 ARCHITECTURE.md §9）。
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

## 11. 数据库备份与恢复（SQLite）

在线安全备份（WAL 模式下同样可用）：
```bash
# 定时任务示例：每天 03:20 备份，保留 14 天
sudo -u feihualing mkdir -p /opt/feihualing/backups
sudo -u feihualing crontab -e
20 3 * * * sqlite3 /opt/feihualing/backend/data/feihualing.db ".backup '/opt/feihualing/backups/feihualing-$(date +\%F).db'" && find /opt/feihualing/backups -name 'feihualing-*.db' -mtime +14 -delete
```
恢复：
```bash
sudo systemctl stop feihualing
cp /opt/feihualing/backups/feihualing-YYYY-MM-DD.db /opt/feihualing/backend/data/feihualing.db
rm -f /opt/feihualing/backend/data/feihualing.db-wal /opt/feihualing/backend/data/feihualing.db-shm
sudo systemctl start feihualing
```
诗词数据可从 `data/raw/` 与脚本重新导入，无需纳入备份（备份重点：用户、对局、错题、统计）。

## 12. 升级流程

```bash
cd /opt/feihualing && git pull（或覆盖新代码）
cd backend && .venv/bin/pip install -r requirements.txt
SWEEPER_ENABLED=0 .venv/bin/python -m flask --app run db upgrade
cd ../frontend && npm install && npm run build
sudo systemctl restart feihualing && sudo systemctl reload nginx
```

## 13. 常见问题

| 现象 | 排查 |
|---|---|
| 502 Bad Gateway | `systemctl status feihualing`；确认 gunicorn 监听 127.0.0.1:5000；看 journal 日志 |
| WebSocket 连接失败（降级为轮询） | 检查 Nginx `/socket.io/` 的 Upgrade/Connection 头与 `proxy_http_version 1.1` |
| 刷新 /games/1 等前端路由 404 | 检查 Nginx `try_files ... /index.html` |
| 数据库被锁（database is locked） | 确认 gunicorn workers=1；不要把外部长事务/大备份与写操作并发；`busy_timeout` 已设为 15s |
| 令字库为空、随机令字报错 | 尚未导入诗词数据：执行 §4.4 的数据导入脚本 |
| 倒计时与客户端不准 | 前端以服务器 `server_time_ms` 校准时钟偏移，确保服务器系统时间准确（NTP） |
| 定时器线程疑似未运行 | 确认 `.env` 中 `SWEEPER_ENABLED=1`；即使延迟/停止，提交与查询接口的惰性超时检查仍会正确判定 |

## 14. Windows 本地开发运行（参考）

```powershell
# 后端
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m flask --app run db upgrade
.venv\Scripts\python scripts\download_poetry.py     # 及后续导入脚本（见 §4.4）
.venv\Scripts\python run.py                          # http://127.0.0.1:5000

# 前端（另开终端）
cd frontend
npm install
npm run dev                                          # http://127.0.0.1:5173
```
