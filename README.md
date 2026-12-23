# 飞花令 · 在线对战小游戏

前后端分离的双人实时飞花令对战应用：用户注册登录、创建房间、邀请对手、在线实时对战，
并支持**人机对战**（创建房间后在房间等待页邀请随机风雅昵称的机器人入座，机器人自动接诗应战）。
玩家进入房间后由系统随机确定令字与先手，双方轮流**自由提交包含令字的真实古诗词句**——
不按预设答案匹配、不要求上下文接龙；系统以真实诗词库精确校验，依据回合时限、提交结果与主动放弃判定胜负，
并自动记录错题、对局历史与个人统计。

- 后端：Python 3.11+ / Flask / Flask-SQLAlchemy / Flask-Migrate / Flask-JWT-Extended / Flask-SocketIO（gevent）/ MySQL 8（PyMySQL；测试可使用 SQLite）
- 前端：Vue 3 / Vite / Vue Router / Pinia / Element Plus / Axios / Socket.IO Client
- 数据：chinese-poetry（诗、词、曲）与 xu-520/Poetry-1（去重合并）两个公开数据集，共 1,012,503 部作品、11,376,746 条诗句、10,360 个可玩令字；来源可追溯，全部默认标记未核验（UNVERIFIED），并提供维基文库低频抽样核验

## 目录结构

```
feihualing/
├── backend/                 # Flask 后端
│   ├── app/                 # 工厂/配置/模型/路由/服务/Socket 事件/工具/错误
│   ├── scripts/             # 诗词数据采集与导入管道
│   ├── data/                # raw（原始数据）/ processed / reports / 数据库 / 截图 / 日志
│   ├── migrations/          # Flask-Migrate 迁移
│   ├── tests/               # pytest 自动化测试 + e2e 联调脚本
│   ├── requirements.txt
│   ├── run.py               # 开发启动入口（gevent）
│   └── .env.example
├── frontend/                # Vue 3 前端（13 个页面）
├── tools/                   # 本地启动监督脚本 run_local.py（被 start.bat 调用）
├── deploy/                  # gunicorn / systemd / Nginx / 生产 env 模板与 MySQL 迁移脚本
├── docs/                    # ARCHITECTURE / DATABASE / API / DATA_SOURCES / DATA_QUALITY / DEPLOYMENT / TEST_REPORT
├── start.bat                # Windows 一键启动本地前后端（关闭窗口即停止全部服务）
├── readme.txt               # 项目开发任务书
└── .gitignore
```

## 快速开始（本地开发，Windows/Linux 通用）

### 0) Windows 一键启动（推荐）

双击或在终端运行根目录的 `start.bat`：脚本会检查 MySQL 连接、初始化表结构（首次）、同时启动后端（:5000）与前端（:5173）并打印访问地址。
**关闭该控制台窗口（或按 Ctrl+C）时，前端与后端全部服务自动停止**（Windows Job Object 保证子进程随启动器一并终止）。
使用前需本机已启动 MySQL 8 并执行过 `deploy/init_mysql.sql`（或已配置 `backend/.env` 的 `DATABASE_URL`）。
同一浏览器可打开两个标签页分别注册登录两个账号对战（登录态按标签页隔离，sessionStorage）。

### 1) 后端

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\pip ...  |  Linux/macOS: .venv/bin/pip ...
.venv/Scripts/pip install -r requirements.txt
cp .env.example .env                      # 可按需修改 DATABASE_URL；默认连接本地 MySQL

# 初始化 MySQL：建库授权（首次，按需修改 deploy/init_mysql.sql 中的密码）
mysql -u root -p < ../deploy/init_mysql.sql
# 建表（Alembic 迁移已兼容 MySQL）
.venv/Scripts/python -m flask --app run db upgrade

# 将已有 SQLite 数据迁入 MySQL（全量约 1.5 分钟；详见 deploy/README.md）
.venv/Scripts/python ../deploy/migrate_sqlite_to_mysql.py --dry-run
.venv/Scripts/python ../deploy/migrate_sqlite_to_mysql.py

# 启动后端（gevent + Socket.IO + 后台超时扫描）
.venv/Scripts/python run.py               # http://127.0.0.1:5000
```

> **从原始数据构建诗词库（没有旧 SQLite 数据时）**：数据采集/导入脚本以 SQLite 作为离线暂存库，
> 先临时设置 `DATABASE_URL` 指向 `backend/data/feihualing.db` 完成建表与脚本导入，再运行迁移脚本写入 MySQL：
>
> ```powershell
> # PowerShell（路径按实际调整）
> $env:DATABASE_URL = "sqlite:///D:/feihualing/backend/data/feihualing.db"
> .venv/Scripts/python -m flask --app run db upgrade
> .venv/Scripts/python scripts/download_poetry.py
> .venv/Scripts/python scripts/import_poetry.py
> .venv/Scripts/python scripts/download_poetry1.py
> .venv/Scripts/python scripts/import_poetry1.py
> .venv/Scripts/python scripts/normalize_poems.py
> .venv/Scripts/python scripts/split_poem_lines.py
> .venv/Scripts/python scripts/build_keyword_index.py
> .venv/Scripts/python scripts/validate_poetry.py
> .venv/Scripts/python scripts/generate_import_report.py
> # 可选：维基文库低频抽样核验（少量抽样，遵守站点限流）
> .venv/Scripts/python scripts/verify_with_wikisource.py --limit 8
> Remove-Item Env:DATABASE_URL
> .venv/Scripts/python ../deploy/migrate_sqlite_to_mysql.py --overwrite
> ```
>
> 数据脚本幂等可重复执行；`data/raw/` 保留原始文件不改动。Linux 下用
> `export DATABASE_URL="sqlite:////opt/feihualing/backend/data/feihualing.db"`（绝对路径 4 个斜杠），
> 导入完成后 `unset DATABASE_URL` 再执行迁移脚本。

### 2) 前端

```bash
cd frontend
npm install
npm run dev                               # http://127.0.0.1:5173（已代理 /api 与 /socket.io 到 5000）
```

打开浏览器访问 `http://127.0.0.1:5173`，任意用两个标签页分别注册两个账号即可开始对战（登录态按标签页隔离）。
生产构建：`npm run build`（产物 `frontend/dist`，由 Nginx 托管）。

### 3) 运行测试

```bash
cd backend
.venv/Scripts/python -m pytest tests/ -q              # 167 个自动化测试
# 联调（需先启动后端与前端，例如通过根目录 start.bat）：
.venv/Scripts/python tests/e2e_two_players.py         # 双账号完整对局（HTTP + Socket.IO，含真实 30s 超时与人机对局）
.venv/Scripts/python tests/ui_e2e_edge.py             # 无头 Edge 真实页面端到端 + 截图
.venv/Scripts/python tests/ui_e2e_new_features.py     # 历史迭代功能验证脚本（界面与入口已演进，最新流程见 docs/TEST_REPORT.md）
```

### 4) 用户管理脚本

命令行向导交互模式（查询用户列表、添加用户、删除用户、修改用户密码）：

```bash
cd backend
.venv/Scripts/python scripts/manage_users.py      # Windows
# .venv/bin/python scripts/manage_users.py         # Linux
```

菜单说明：

| 选项 | 功能 | 说明 |
|---|---|---|
| 1 | 查询用户列表 | 显示全部用户的 ID、用户名、类型（普通/机器人）、状态、头像、注册时间及统计 |
| 2 | 添加用户 | 按注册规则校验用户名（2~30 位，中文/英文/数字/下划线）与密码（8~64 位含字母和数字），密码哈希存储 |
| 3 | 删除用户 | 输入用户名或 ID，显示关联数据并二次确认；关联对局/行动/错题/房间记录一并清理，投稿诗词保留并解除归属，头像文件一并删除 |
| 4 | 修改用户密码 | 输入用户名或 ID 设置新密码（两次确认），旧登录令牌立即失效 |
| 0 | 退出 | 结束向导 |

## 游戏规则要点

- 两名玩家进入同一房间，房主开局；系统（或房主自定义）确定令字，随机决定先手。
- 轮到你时，在回合时限（30~120 秒，默认 60）内提交任意**真实存在于诗词库**、**包含本局令字**、**本局未使用过**的古诗词句。
- 支持自由接诗：可提交单句或同一作品中连续的几句（如「床前明月光，疑是地上霜。」），标点与空白差异自动规范化，汉字必须完全一致（不做模糊/拼音/繁简转换）。
- 以下情况提交者立即判负、对手获胜：提交不存在诗句（INVALID_POEM）、不含令字（MISSING_KEYWORD）、重复诗句（DUPLICATE_POEM）、回合超时（TIMEOUT）、主动放弃（RESIGNED）。
- 每回合成功作答后倒计时完整重置；所有判定与计时以服务器为准，前端只负责展示。
- 判负的错误提交自动进入个人错题本；超时与放弃不记错题。

## 用户使用说明

| 页面 | 功能 |
|---|---|
| 注册 / 登录 | 用户名 2~30 位（中英文/数字/下划线）；密码 8~64 位含字母和数字；JWT 登录态，退出或改密后旧 Token 失效；登录态保存在当前标签页（sessionStorage），不同标签页可同时登录不同账号 |
| 首页 | 欢迎信息、玩法要点与 2 个行动入口卡片（仅显示卡片名称：创建房间、添加诗词）；顶部导航栏负责页面入口（游戏大厅、诗词库、错题本、游戏记录），右上角用户头像与昵称进入个人中心；导航与卡片不重复，左上角为古风飞花令徽标 |
| 游戏大厅 | 仅展示等待玩家加入的房间（1/2 人且 WAITING，房主/人数/令字模式/时限/创建时间，分页）；「加入」或进入自己创建的房间；已满/进行中房间不展示；玩家全部离开后房间解散并从数据库删除，空出的最小房间号会被后续创建复用 |
| 创建房间 | 房间名称（2~30 字符，中文/英文/数字）、令字模式（随机 / 自定义单字，自定义令字须在合法令字库中，前端即时校验不合法时禁止创建）、回合时限（30/45/60/75/90/105/120 秒）；右侧展示对局流程说明；房间号复用当前最小空闲号，不再随每次创建自增 |
| 邀请机器人（人机对战） | 已取消独立的「人机对战」入口；创建房间后在房间等待页由房主点击「邀请机器人」，选择难度（简单/普通/困难，机器人每局最多作答 3/5/8 句，达到上限后主动认输）并邀请一名机器人入座（随机风雅昵称，如「青莲居士」「东坡居士」「易安居士」，带「机器人」标识）；等待页与对局页显示机器人难度；点击「开始游戏」进入对局；轮到机器人时其自动提交包含令字（含自定义令字）的真实诗句（约 1.5~4 秒），自动避开超长与校勘标记句、校验失败自动换句，无句可答时自动认输；对局结束后机器人自动离座，点击「再来一局」不会自动邀请机器人或开局；空闲机器人账号优先复用，后台定时清理不活跃孤儿机器人账号（`BOT_CLEANUP_*` / `BOT_INACTIVE_TTL_SECONDS` 可配），防止用户表膨胀 |
| 添加诗词 / 我的诗词 | 主页「添加诗词」或顶部导航「我的诗词」进入管理页：按数据库诗词表字段填写标题、作者、朝代、文体、来源/出处与正文（实时预览拆分诗句）；添加到题库后立即进入诗词库、可用于对局及机器人选句；每个用户可修改或删除自己添加的诗词（仅本人可管理，他人只读） |
| 房间等待页 | 实时展示双方入座（Socket 推送）；房主可修改名称/令字/时限（自定义令字同样校验合法令字库）、点击「邀请机器人」并「开始游戏」（人数不足时点击会有明确提示）；离开房间：房主离开自动移交给另一位玩家，最后一名玩家离开（或页面关闭/断线宽限后）房间自动解散并从数据库删除；对局结束后房间保留给仍在房间内的真人玩家用于「再来一局」 |
| 游戏对战页 | 本局令字印章、双方状态（机器人带标识）、服务器校准倒计时圆环（<10 秒变红提醒）、已提交诗句流（含作者/作品/朝代/有效或判负原因）、输入框（回车提交）、「放弃本局」（二次确认，文案按任务书） |
| 游戏结果页 | 胜负、结束原因、对局用时、本局令字、完整对战记录；返回大厅 / 查看记录（离开结果页会自动退出当前房间）/ 再来一局：复用当前房间并回到等待页，由房主点击「开始游戏」开始下一局（房间内有两名玩家时也需房主确认开始；有人已离开则等待新玩家或由房主邀请机器人；上一局为人机对局时不会自动邀请机器人或自动开局） |
| 错题本 | 按令字与错误类型筛选、分页；详情（令字、原始输入、关联诗句等）；单条删除与「清空错题本」（二次确认后清空本人全部错题，不影响他人） |
| 游戏记录 | 对手（显示头像、人机对局显示机器人标识）、令字、胜负、结束原因、时间；进入进行中对局或查看历史结果 |
| 个人中心 | 账户信息与头像、总对局/胜场/负场/胜率/有效提交/错题数量、修改密码（成功后重新登录）；支持上传自定义头像（PNG/JPG/WebP/GIF ≤ 2MB），并可一键「恢复默认头像」（按用户名自动生成的默认头像） |
| 诗词库 | 按作品名称/作者/朝代/令字/诗句内容检索；用户投稿作品带「我的投稿 / 用户投稿」标记；作品详情（全文、拆分诗句、来源与核验状态、投稿者）；「令字查句」按单字列出诗句；页面右上角提供「添加诗词」入口 |

> 界面已结合 UI/UX Pro Max 设计规范（宣纸 E-Ink 风格、中文衬线字体搭配、SVG 图标、可见焦点环、移动端适配、空状态与加载反馈、减少动态效果支持）对全部页面统一优化；全部页面提示文案已做精简与语病检查。用户头像未上传或恢复默认时，按用户名首字与稳定配色自动生成默认头像，并在导航栏、大厅、房间、对战、结果、历史等位置统一显示。

## 文档索引

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 系统架构、请求处理顺序、匹配与判重算法、状态机、并发控制、Socket 事件矩阵
- [docs/DATABASE.md](docs/DATABASE.md) — MySQL 数据库表结构、索引、ER 关系、迁移原则与兼容性说明
- [docs/API.md](docs/API.md) — 全部 REST 接口、统一响应、错误码表、WebSocket 事件
- [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) — 数据来源、许可与合规、采集工作流、脚本说明
- [docs/DATA_QUALITY.md](docs/DATA_QUALITY.md) — 数据特征（繁简混存等）、清洗规则、异常统计、核验记录
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Linux 生产部署（MySQL、Gunicorn+gevent、Nginx+WebSocket、HTTPS、systemd、日志、备份恢复）
- [docs/TEST_REPORT.md](docs/TEST_REPORT.md) — 自动化测试、并发测试、MySQL 迁移验证、联调与浏览器验证结果、验收对照
- `deploy/` — Gunicorn/systemd/Nginx/生产 env 模板，MySQL 初始化 SQL、SQLite → MySQL 迁移脚本与使用说明（`deploy/README.md`）

## 数据与来源说明

- 诗词原文来自 [chinese-poetry](https://github.com/chinese-poetry/chinese-poetry)（commit `b8594f81…`，仓库整理成果为 MIT 许可；上游文本版权与校勘状态不由此担保）与 [xu-520/Poetry-1](https://github.com/xu-520/Poetry-1)（commit `0039c693…`，仓库整理成果为 MIT 许可；上游文本版权与校勘状态不由此担保）。
- Poetry-1 数据导入时以 OpenCC 简繁归一 + 纯汉字正文指纹与 chinese-poetry 及自身去重：853,389 行中跳过损坏行 7 行、合并既有作品重复 226,388 行、合并内部重复 102 行，新增 626,892 部作品（并为既有/新增作品补充 Poetry-1 来源记录），同一作品不重复入库。
- 所有导入记录 `verification_status=UNVERIFIED`，来源许可与核验状态分开存储于 `poem_sources`；`全唐诗` 为繁体、`宋词` 等为简体，原样保留不做转换（如全唐诗《静夜思》为"牀前看月光…舉頭望山月"版本）。
- 不使用任何 AI 生成诗句填充题库；不编造作者/朝代/出处；异常记录打标保留、不删除不擅改。
- 维基文库仅通过官方 MediaWiki API 低频抽样核验少量作品（记录页面标题/URL/revision id），演示 VERIFIED/DISPUTED 状态流转；ctext.org 仅作人工核对参考，不做程序化抓取。
- 导入报告：`backend/data/reports/import_report_*.{json,md}`；质量检查：`validation_report_*.json`。

## 已知限制

- 部署为单进程（gunicorn gevent workers=1，适配进程内 Socket.IO 连接映射、分段锁与 sweeper）；数据库已迁移至 MySQL，多进程演进（Redis message_queue / 共享状态）方案见 ARCHITECTURE.md §9。
- 断线判负（PLAYER_DISCONNECTED）未启用：断线由回合超时兜底，重连自动同步对局快照。
- `axios` 固定为 1.7.9（本机 npm 安全策略拦截了更新的版本）。
