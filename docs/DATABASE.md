# 数据库设计（DATABASE）

数据库：MySQL 8.0+（InnoDB，utf8mb4 / utf8mb4_unicode_ci，PyMySQL 驱动），默认连接串 `mysql+pymysql://feihualing:feihualing@127.0.0.1:3306/feihualing?charset=utf8mb4`，由 Flask-Migrate（Alembic）管理结构变更。自动化测试与离线诗词数据管道暂存使用临时/本地 SQLite（通过 `DATABASE_URL` 切换，SQLite 兼容钩子保留）。
所有时间字段存 UTC；所有业务键 NOT NULL；主键均为 INTEGER 自增且非空。

## 1. 关系总览

```mermaid
erDiagram
    users ||--o{ game_rooms : "host_id"
    users ||--o{ game_players : "user_id"
    game_rooms ||--o{ game_players : "room_id"
    game_rooms ||..o{ games : "room_id（逻辑引用，无外键；房间解散后删除，名称存 games.room_name 快照）"
    users ||--o{ games : "player1_id/player2_id/current_player_id/winner_id/loser_id"
    games ||--o{ game_moves : "game_id"
    users ||--o{ game_moves : "player_id"
    poems ||--o{ poem_lines : "poem_id"
    poems ||--o{ poem_sources : "poem_id"
    poem_lines ||--o{ poem_line_keywords : "poem_line_id"
    keywords ||--o{ poem_line_keywords : "keyword_id"
    poem_lines ||--o{ game_moves : "poem_line_id (可空)"
    poem_lines ||--o{ mistakes : "poem_line_id (可空)"
    users ||--o{ mistakes : "user_id"
    games ||--o{ mistakes : "game_id"
    users ||--o{ idempotency_records : "user_id"
    users ||--o{ revoked_tokens : "独立表(无FK)"
```

## 2. 表结构

### 2.1 users — 用户

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| username | VARCHAR(30) NOT NULL UNIQUE | 2~30 字符，中文/英文/数字/下划线 |
| password_hash | VARCHAR(255) NOT NULL | werkzeug 哈希，禁止明文 |
| token_version | INTEGER NOT NULL DEFAULT 1 | 改密时 +1，使旧 JWT 失效 |
| is_active | BOOLEAN NOT NULL DEFAULT 1 | |
| is_bot | BOOLEAN NOT NULL DEFAULT 0 | 是否为机器人账号（人机对战自动创建，随机风雅昵称，不可登录） |
| avatar_filename | VARCHAR(255) NULL | 自定义头像文件名（存于 `AVATAR_UPLOAD_DIR`，默认 `backend/data/avatars/`）；NULL 表示使用按用户名自动生成的默认头像；可通过 `DELETE /api/users/avatar` 恢复默认 |
| created_at | DATETIME NOT NULL | |
| updated_at | DATETIME NOT NULL | |

个人数据空间：错题本（mistakes.user_id）与统计信息（按需聚合）随用户创建天然存在，无需单独建表。

### 2.2 poems — 诗词作品

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| title | VARCHAR(255) NOT NULL | 作品名；词取词牌名（部分带题目） |
| author | VARCHAR(120) NOT NULL | 作者；缺失来源数据填"佚名"并标记 ANOMALY |
| dynasty | VARCHAR(30) NOT NULL | 唐/宋/元/五代/先秦/汉/清/明/魏晋/南北朝 等（统一中文） |
| content | MEDIUMTEXT NOT NULL（SQLite 为 TEXT） | **原始正文**（段落以 `\n` 连接，绝不修改）；长篇作品可达 2.1 万字符 / UTF-8 约 6.5 万字节，MySQL 使用 MEDIUMTEXT（16MB） |
| genre | VARCHAR(30) NOT NULL | 诗/词/曲/诗经/楚辞（题库仅收录诗、词、曲） |
| normalized_content | MEDIUMTEXT NOT NULL（SQLite 为 TEXT） | 规范化正文（标点/空白规范化，不改汉字） |
| source | VARCHAR(255) NOT NULL | 数据集来源标识（如 `chinese-poetry/全唐诗/poet.tang.0.json`） |
| content_hash | CHAR(64) NOT NULL | sha256(换行统一后的原始正文) |
| quality_flag | VARCHAR(16) NOT NULL DEFAULT 'OK' | `OK` / `ANOMALY`（异常/待核验，保留不删除） |
| quality_note | TEXT NULL | 异常说明 |
| created_by_id | INTEGER NULL（无外键） | 用户投稿作品的创建者 users.id；系统导入作品为 NULL；仅创建者可修改/删除 |
| created_at | DATETIME NOT NULL | |

- 唯一：`uq_poems_title_author_hash (title, author, content_hash)` — 支撑导入幂等与用户投稿去重。
- 索引：`title`、`author`、`dynasty`、`content_hash`、`created_by_id`；MySQL 额外包含 ngram 全文索引 `ft_poems_search (title, author, content) WITH PARSER ngram`（迁移 `a7b8c9d0e1f2`，通过 `deploy/migrate_sqlite_to_mysql.py` 重建时由脚本自动补齐），用于诗词库检索时先缩小候选集，再按原 `LIKE` 条件精确校验。
- 同文本多来源不丢失：同 (title, author, content_hash) 只建一条 poem，来源全部写入 poem_sources。
- 同题标点变体（文本 hash 不同）各建一条 poem，均保留。
- 用户投稿（POST /api/poems）：服务端自动写入 `normalized_content`、`content_hash`（sha256(正文)）、`poem_lines`、`poem_line_keywords`、`poem_sources(source_type='user_submitted', verification_status='UNVERIFIED')`，并同步 `keywords.line_count/is_playable`；修改正文时重建诗句与索引；删除时回退关键词计数并将历史 `game_moves.poem_line_id/end_line_id`、`mistakes.poem_line_id` 置空。

### 2.3 poem_lines — 拆分后的诗句

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| poem_id | INTEGER NOT NULL FK poems.id ON DELETE CASCADE | |
| line_index | INTEGER NOT NULL | 在原文中的顺序，从 0 起 |
| original_text | TEXT NOT NULL | 拆句原文（含句末标点） |
| normalized_text | TEXT NOT NULL | 标点/空白规范化文本 |
| match_text | VARCHAR(255) NOT NULL | 仅汉字，匹配用（原 VARCHAR(80)，迁移 `c3d4e5f6a7b8` 放宽以兼容历史长句数据） |

- 唯一：`uq_poem_lines_poem_index (poem_id, line_index)`。
- 索引：`match_text`（精确/前缀匹配核心索引）；`ix_poem_lines_id_poem (id, poem_id)`（迁移 `f1a2b3c4d5e6`，按诗句 ID 反查作品 ID 的覆盖索引，加速按令字筛选作品）。

### 2.4 poem_sources — 数据来源与核验（许可与核验分开记录）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| poem_id | INTEGER NOT NULL FK poems.id | |
| source_name | VARCHAR(100) NOT NULL | `chinese-poetry` / `Poetry-1` / `wikisource` 等 |
| source_url | VARCHAR(500) NOT NULL | 文件/页面 URL |
| source_type | VARCHAR(50) NOT NULL | `github_dataset` / `mediawiki_api` 等 |
| source_version | VARCHAR(100) NULL | 仓库 commit SHA / 数据版本 |
| source_revision | VARCHAR(100) NULL | 页面 revision id 等 |
| license | VARCHAR(255) NULL | 来源许可（如 `MIT (repository)`，注明不覆盖上游文本） |
| base_edition | VARCHAR(255) NULL | 底本说明 |
| verification_status | VARCHAR(16) NOT NULL DEFAULT 'UNVERIFIED' | `UNVERIFIED` / `VERIFIED` / `DISPUTED` / `REJECTED` |
| verification_note | TEXT NULL | 核验说明 |
| fetched_at | DATETIME NOT NULL | 获取时间 |
| verified_at | DATETIME NULL | 核验时间 |

- 唯一：`uq_poem_sources_poem_source (poem_id, source_name, source_url)`；索引 `verification_status`。

### 2.5 keywords — 字符/令字表

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| character | VARCHAR(4) NOT NULL UNIQUE | 单个汉字 |
| line_count | INTEGER NOT NULL DEFAULT 0 | 包含该字的诗句数 |
| is_playable | BOOLEAN NOT NULL DEFAULT 0 | 合法令字：`line_count >= 20`（阈值可配） |

- 索引：`is_playable`、`line_count`。表保存全部出现过的汉字；`is_playable=1` 才是合法令字。
- 随机模式从 `is_playable=1` 的可玩令字中均匀抽取。

### 2.6 poem_line_keywords — 诗句↔汉字索引（多对多）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| poem_line_id | INTEGER NOT NULL FK poem_lines.id ON DELETE CASCADE | |
| keyword_id | INTEGER NOT NULL FK keywords.id | |

- 唯一：`uq_plk_line_keyword (poem_line_id, keyword_id)`；覆盖索引 `ix_plk_keyword_id (keyword_id, poem_line_id)`（按令字查诗句、统计与机器人随机抽样均走覆盖索引，避免大表回表随机 I/O）。
- 每条诗句的去重汉字各一行，标点与空白不入索引。

### 2.7 game_rooms — 游戏房间

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | 房间号；应用层按当前最小空闲正整数分配并复用已释放的房间号 |
| room_name | VARCHAR(30) NOT NULL | 2~30 字符，中文/英文/数字 |
| host_id | INTEGER NOT NULL FK users.id | 房主 |
| status | VARCHAR(10) NOT NULL DEFAULT 'WAITING' | `WAITING`/`PLAYING`（`FINISHED`/`CLOSED` 仅保留为事件快照兼容值；对局结束后回到 WAITING 供「再来一局」复用，最后一名真人离开后房间行删除） |
| keyword_mode | VARCHAR(10) NOT NULL | `RANDOM` / `CUSTOM` |
| custom_keyword | VARCHAR(4) NULL | 仅 CUSTOM 模式 |
| bot_difficulty | VARCHAR(10) NULL | 邀请机器人时选择的难度：`EASY`/`NORMAL`/`HARD`（最多作答 3/5/8 句）；无机器人时为 NULL |
| timeout_seconds | INTEGER NOT NULL DEFAULT 60 | CheckConstraint `30 <= timeout_seconds <= 120` |
| created_at | DATETIME NOT NULL | |
| updated_at | DATETIME NOT NULL | |

- 索引：`status`、`host_id`、`created_at`。

### 2.8 game_players — 房间玩家

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| room_id | INTEGER NOT NULL FK game_rooms.id | |
| user_id | INTEGER NOT NULL FK users.id | |
| joined_at | DATETIME NOT NULL | |

- 唯一：`uq_game_players_room_user (room_id, user_id)`（防重复加入）；索引 `user_id`。
- 每房间最多 2 人由业务层 + 房间锁 + 状态校验保证。
- 机器人玩家（`users.is_bot=1`）同样是 `game_players` 成员，与真人玩家无差别参与对局与历史记录。
- 成员离线/离开处理：房主离开时若仍有其他成员则 `game_rooms.host_id` 移交最早加入者；房间无剩余真人成员时自动解散——删除该房间的 `game_players` 行并在同一事务中删除 `game_rooms` 行。对局结算成功时移除机器人成员、保留仍在房间内的真人成员并将房间状态置回 WAITING；房间删除后其房间号可被新建房间复用。
- 大厅展示口径：只列出仍有空位的等待房间（`status='WAITING'` 且成员数恰好 1）。

### 2.9 games — 对局

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| room_id | INTEGER NOT NULL（无外键） | 房间标识（逻辑引用）；房间在结算/解散后删除，故不设外键 |
| room_name | VARCHAR(30) NOT NULL DEFAULT '' | 房间名称快照（开局时从 game_rooms 复制；历史/结果页展示用，不依赖房间行） |
| keyword | VARCHAR(4) NOT NULL | 本局令字 |
| bot_difficulty | VARCHAR(10) NULL | 人机对局难度快照（EASY/NORMAL/HARD）；真人局为 NULL |
| player1_id | INTEGER NOT NULL FK users.id | 先加入者（房主） |
| player2_id | INTEGER NOT NULL FK users.id | 后加入者 |
| current_player_id | INTEGER NOT NULL FK users.id | 当前行动玩家 |
| status | VARCHAR(10) NOT NULL | `PLAYING`/`FINISHED` |
| winner_id | INTEGER NULL FK users.id | 结算后必填 |
| loser_id | INTEGER NULL FK users.id | 结算后必填 |
| end_reason | VARCHAR(24) NULL | `TIMEOUT`/`RESIGNED`/`INVALID_POEM`/`DUPLICATE_POEM`/`MISSING_KEYWORD`/`PLAYER_DISCONNECTED`/`NORMAL` |
| timeout_seconds | INTEGER NOT NULL | CheckConstraint 30~120（开局时从房间复制） |
| turn_number | INTEGER NOT NULL DEFAULT 1 | 当前回合号（CAS 用） |
| turn_started_at | DATETIME NOT NULL | 本回合开始时间 |
| turn_deadline | DATETIME NOT NULL | 本回合截止时间（服务器时间） |
| started_at | DATETIME NOT NULL | |
| finished_at | DATETIME NULL | |
| created_at | DATETIME NOT NULL | |

- 索引：`(status, turn_deadline)`（sweeper 扫描）、`room_id`、`player1_id`、`player2_id`、`current_player_id`。

### 2.10 game_moves — 行动记录

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| game_id | INTEGER NOT NULL FK games.id | |
| player_id | INTEGER NOT NULL FK users.id | |
| poem_line_id | INTEGER NULL FK poem_lines.id | 命中句段的起始行；未命中为 NULL |
| end_line_id | INTEGER NULL FK poem_lines.id | 命中句段的结束行 |
| line_count | INTEGER NOT NULL DEFAULT 0 | 命中句段的行数（0 表示未命中） |
| submitted_text | TEXT NOT NULL | 玩家原始输入 |
| normalized_text | TEXT NOT NULL | 规范化输入 |
| matched_text | VARCHAR(255) NULL | 命中句段的规范化文本（仅汉字） |
| valid_text_key | VARCHAR(255) NULL | 有效提交为 `matched_text`，无效提交为 `NULL`；用于跨方言唯一索引判重（迁移 `b2c3d4e5f6a7` 新增并回填） |
| turn_number | INTEGER NOT NULL | 提交时回合号 |
| submitted_at | DATETIME NOT NULL | 服务器接收时间 |
| is_valid | BOOLEAN NOT NULL DEFAULT 0 | 有效提交 1 / 无效 0 |
| error_type | VARCHAR(24) NULL | 无效原因：`POEM_NOT_FOUND`/`KEYWORD_MISSING`/`DUPLICATE` |
| request_id | VARCHAR(64) NOT NULL | 客户端请求 ID |

- 唯一：`uq_game_moves_game_request (game_id, request_id)`。
- 唯一：`uq_game_moves_valid_text (game_id, valid_text_key)`（判重兜底；MySQL 与 SQLite 唯一索引均允许多个 NULL，因此仅对有效提交生效，等价于原 SQLite 部分索引 `(game_id, matched_text) WHERE is_valid = 1`）。
- 索引：`game_id`、`player_id`。
- 无效提交（导致判负的三类）也会写入本表（`is_valid=0` + `error_type`），保证"完整对战记录"包含致负一手。

### 2.11 mistakes — 个人错题本

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER NOT NULL FK users.id | |
| game_id | INTEGER NOT NULL FK games.id | |
| keyword | VARCHAR(4) NOT NULL | 本局令字 |
| original_input | TEXT NOT NULL | 用户原始输入 |
| normalized_input | TEXT NOT NULL | 规范化输入 |
| error_type | VARCHAR(24) NOT NULL | `POEM_NOT_FOUND` / `KEYWORD_MISSING` / `DUPLICATE` |
| error_reason | TEXT NOT NULL | 可读原因 |
| poem_line_id | INTEGER NULL FK poem_lines.id | 能关联时填写（KEYWORD_MISSING/DUPLICATE 的命中行） |
| request_id | VARCHAR(64) NOT NULL | 来源请求 ID（信息性） |
| created_at | DATETIME NOT NULL | |

- 索引：`(user_id, created_at)`、`(user_id, keyword)`、`(user_id, error_type)`。
- 不以 (user_id, 内容) 做唯一约束；重试去重由 idempotency_records 保证。
- 超时、主动放弃不写入本表。删除为硬删除，仅限本人。

### 2.12 revoked_tokens — 已吊销 JWT

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| jti | VARCHAR(64) NOT NULL UNIQUE | JWT ID |
| revoked_at | DATETIME NOT NULL | |

### 2.13 idempotency_records — 请求幂等记录

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER NOT NULL FK users.id | |
| request_id | VARCHAR(64) NOT NULL | 客户端 UUID |
| endpoint | VARCHAR(32) NOT NULL | `submit` / `resign` |
| game_id | INTEGER NULL | |
| response_json | TEXT NOT NULL | 首次响应快照 |
| created_at | DATETIME NOT NULL | |

- 唯一：`uq_idempotency_user_request (user_id, request_id)`。

### 2.14 import_runs — 数据导入批次记录

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| dataset | VARCHAR(60) NOT NULL | 数据集名 |
| source_version | VARCHAR(100) NULL | commit SHA |
| status | VARCHAR(16) NOT NULL | `RUNNING`/`DONE`/`FAILED` |
| started_at | DATETIME NOT NULL | |
| finished_at | DATETIME NULL | |
| stats_json | TEXT NULL | 本批次统计 |
| note | TEXT NULL | |

## 3. 设计要点与约束

- **单次结算**：`games` 的条件 UPDATE（`WHERE id=? AND status='PLAYING' AND turn_number=?` 或 `status='PLAYING'`）依赖 InnoDB 事务与行锁/条件更新；`turn_number` 变化用于提交 CAS。结算成功（rowcount=1）的同一事务内移除机器人成员、清空房间 `bot_difficulty` 并将房间置回 WAITING；无真人剩余时才删除 `game_players` 与 `game_rooms` 记录。SQLite 测试/回退模式下写事务在首条写语句前以 `BEGIN IMMEDIATE` 开启（读语句不占锁），语义一致。
- **CheckConstraint**：`game_rooms.timeout_seconds` 与 `games.timeout_seconds` 均在数据库层限制 30~120，业务层再校验一次。
- **删除策略**：用户、对局、系统导入诗词均不做级联删除；`poem_lines`/`poem_line_keywords` 随诗作级联；用户投稿作品允许创建者删除（历史引用置空）。错题硬删除。房间按生命周期清理：对局结束后保留房间（机器人成员离座、真人成员保留）供「再来一局」复用；无剩余真人成员时删除房间与其成员记录，释放的房间号可复用（历史对局通过 `games.room_name` 快照展示房间名）。
- **迁移原则**：每次模型变更通过 Flask-Migrate 生成迁移脚本；迁移不得删除已有用户/对局/诗词数据（只增不改不删）；初始迁移一次建全全部表。例外：迁移 `c8a1f0d2e3b4` 按产品需求为 `games` 增加 `room_name` 快照（并回填）、移除 `games.room_id` 外键并清理历史遗留的 `CLOSED`/`FINISHED` 房间记录；SQLite 无法在事务内切换 `PRAGMA foreign_keys`，故 `migrations/env.py` 为迁移使用独立连接（不开启外键强制）；MySQL 分支通过 inspector 查询自动命名外键后再删除。迁移 `e5b7c9d1a2f3` 为 `poems` 增加 `created_by_id` 列与索引（用户投稿管理，轻量 ADD COLUMN 不重建 9 万行作品表）。迁移 `a1b2c3d4e5f6` 为 `users` 增加 `avatar_filename` 列（自定义头像，NULL 使用默认头像）；头像文件存放于 `backend/data/avatars/`（已加入 `.gitignore`），文件名 `u{user_id}_{随机串}.{png|jpg|webp|gif}`，替换或恢复默认时删除旧文件。迁移 `b2c3d4e5f6a7` 新增 `game_moves.valid_text_key` 并回填（`is_valid=1` 时等于 `matched_text`），将原 SQLite 部分唯一索引 `uq_game_moves_valid_text` 替换为 `(game_id, valid_text_key)` 唯一索引。迁移 `c3d4e5f6a7b8` 将 `poem_lines.match_text` 放宽为 `VARCHAR(255)`（历史数据最长 123 字符；仅 MySQL 执行 ALTER，SQLite 不限制 VARCHAR 长度）。迁移 `d4e5f6a7b8c9` 将 `poems.content` / `poems.normalized_content` 在 MySQL 中由 TEXT 放宽为 MEDIUMTEXT（长文作品约 2.1 万字符 / UTF-8 约 6.5 万字节，已接近或超过 TEXT 64KB 上限；SQLite TEXT 本身不限长度，无需重建）。迁移 `e5f6a7b8c9d0` 将 `poem_line_keywords.ix_plk_keyword_id` 扩展为覆盖索引 `(keyword_id, poem_line_id)`（MySQL 先建临时索引、再删旧索引并重命名，避免外键依赖导致无法删除）。迁移 `f1a2b3c4d5e6` 为 `poem_lines` 增加覆盖索引 `ix_poem_lines_id_poem (id, poem_id)`，避免按令字查作品时回表读取千万级诗句聚簇索引。迁移 `a7b8c9d0e1f2` 在 MySQL 侧为 `poems` 增加 ngram 全文索引 `ft_poems_search (title, author, content) WITH PARSER ngram`（SQLite 跳过），用于加速诗词库多条件检索；原 `LIKE` 精确语义保持不变。迁移 `b8c9d0e1f2a3` 为 `game_rooms` 与 `games` 增加可空的 `bot_difficulty` 列（人机对局难度分级与机器人作答上限判定）。
- **MySQL 实现与兼容**：DATETIME 统一存 UTC（naive UTC，应用层 `utcnow`）；库/表/连接字符集 `utf8mb4`（MySQL 8 默认排序规则 `utf8mb4_0900_ai_ci` 下建库显式使用 `utf8mb4_unicode_ci`）；原 SQLite 部分唯一索引改为 `valid_text_key` 普通列 + 唯一索引（多 NULL 允许）；机器人随机选句按方言使用 `RAND()`（MySQL）/`RANDOM()`（SQLite）；SQLAlchemy 引擎按方言配置（MySQL：`pool_pre_ping`、`pool_recycle=3600`、`connect_timeout=10`；SQLite：`check_same_thread=False`、`timeout=15`）；`app/extensions.py` 的 SQLite 按需写事务钩子仅对 `sqlite3.Connection` 生效，在 MySQL 连接上自动跳过；长正文字段使用 `Text().with_variant(MEDIUMTEXT(), "mysql")`，SQLite 仍为 TEXT。
- **SQLite → MySQL 数据迁移**：`deploy/init_mysql.sql` 创建数据库与账号授权；`deploy/migrate_sqlite_to_mysql.py` 按最新模型在 MySQL 建表（等价 Alembic head）、按外键顺序分批复制全部 14 张表（保留主键 ID、自动补齐旧库缺失列并回填 `valid_text_key`）、逐表核对行数并写入 `alembic_version`；支持 `--dry-run` 预览与 `--overwrite` 清空重导，详见 `deploy/README.md`。合并 chinese-poetry 与 Poetry-1 后最终数据约 7,894 万行（其中 `poems` 1,012,503、`poem_lines` 11,376,746、`poem_sources` 1,242,361、`poem_line_keywords` 65,295,126）；本机全量迁移实测约 55.3 分钟（3318.6 秒）。
- **统计口径**：总对局数 = 已结束对局（win+loss）；胜率 = wins / (wins+losses)（无对局为 0）；累计有效提交 = `game_moves.is_valid=1` 计数；错题数 = `mistakes` 计数。
