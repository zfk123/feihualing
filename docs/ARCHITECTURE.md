# 系统架构设计（ARCHITECTURE）

飞花令在线对战小游戏：前后端分离的双人实时对战应用。后端 Flask 统一掌控游戏规则、计时、判负与结算；前端 Vue 3 负责展示与交互。

## 1. 总体架构

```
┌─────────────┐   HTTP REST (/api/*)    ┌──────────────────────────────────┐
│  Vue 3 SPA  │ ──────────────────────▶ │  Flask 后端 (gevent 单进程)       │
│  Vite 构建  │ ◀────────────────────── │  ├─ routes  (参数校验/响应)       │
│  Element+   │   Socket.IO (/socket.io)│  ├─ services (业务逻辑/状态机)    │
└─────────────┘ ◀──────────────────────▶│  ├─ models  (SQLAlchemy ORM)     │
                                        │  ├─ socket_events (实时广播)      │
                                        │  └─ sweeper (后台超时扫描线程)    │
                                        └───────────────┬──────────────────┘
                                                        │
                                                ┌───────────────┐
                                                │ MySQL 8       │
                                                │ InnoDB/utf8mb4│
                                                │ 迁移由 Alembic │
                                                └───────────────┘
```

- 技术栈：Python 3.11+（本机 3.12）、Flask、Flask-SQLAlchemy、Flask-Migrate、Flask-CORS、Flask-JWT-Extended、Flask-SocketIO（`async_mode='gevent'`）、MySQL 8 + PyMySQL（自动化测试与离线数据管道暂存使用 SQLite）。
- 生产部署：`gunicorn -k gevent -w 1`（单 worker，见 §9 与 DEPLOYMENT.md）。
- 目录：`backend/`（app/{models,routes,services,socket_events,utils,errors}、scripts/、data/、migrations/、tests/、run.py）、`frontend/`、`docs/`、`deploy/`、`deploy/`（MySQL 初始化与 SQLite → MySQL 迁移脚本）。

分层职责：
- `routes`：解析请求、参数校验（格式/类型/长度）、调用 service、统一响应。不含业务规则。
- `services`：全部业务逻辑、事务边界、并发控制、在提交后触发 socket 广播。
- `models`：SQLAlchemy 模型与约束。
- `socket_events`：连接鉴权、频道订阅、事件收发。
- `utils`：可注入时钟、文本规范化、统一响应、校验器、分段锁、序列化。
- `errors`：业务异常类型、错误码表、全局异常处理器。

## 2. 统一响应与错误处理

所有 REST 接口返回：

```json
{ "code": 0, "message": "success", "data": {} }
```

- 成功：`code=0`，HTTP 200。
- 业务错误：`code` 非 0，HTTP 状态与错误类别一致（400 校验 / 401 未认证 / 403 无权限 / 404 不存在 / 409 状态冲突 / 500 内部错误），`data` 可携带附加信息。
- 错误码表集中在 `app/errors/codes.py`（见 docs/API.md §2）。未捕获异常由全局处理器转为 500 统一响应并记录日志。

## 3. 用户认证

- 注册：用户名（去首尾空格后 2~30 字符，仅中文/英文/数字/下划线，唯一）、密码（8~64 位，至少含一个字母和一个数字，两次一致），`werkzeug.security.generate_password_hash`（scrypt/pbkdf2）哈希保存。
- 登录：返回 JWT（`identity=user_id`，有效期 7 天）+ 用户基本信息。JWT payload 含 `jti` 与 `ver`（对应 `users.token_version`）。
- Token 失效三途径：过期；登出（`jti` 写入 `revoked_tokens` 表，JWT loader 校验拒绝）；修改密码（`users.token_version += 1`，旧 token 的 `ver` 不匹配即失效）。
- 身份来源：所有接口只信任 JWT 中的 user_id，不接受前端传入的 user_id 决定身份。

## 4. 飞花令规则实现

### 4.1 玩法与自由接诗

- 双人交替提交任意真实古诗词句，只要命中诗词库、包含本局令字、本局内未使用过。
- 不按上下句、不设固定答案表、不做上下文推断。

### 4.2 文本规范化（`utils/text_norm.py`）

- 输入：去首尾与内部空白、全半角统一、常见中文标点规范化（如 `,`→`，`、`?`→`？`、`!`→`！`、`;`→`；`、`:`→`：`），得到 `normalized_input`。
- `match_text`：仅保留汉字（CJK 基本区 `一-鿿`），剔除所有标点、空白、字母数字等。
- 不允许：修改汉字、拼音匹配、同音字替换、语义相似度、AI 推测。规范化仅用于匹配，原始输入始终原样保存。
- 长度限制：原始输入 ≤100 字符、汉字 ≤50 个，超出报 400 校验错误。

### 4.3 诗句匹配算法

`poem_lines` 每条存 `original_text`（拆句原文，含句末标点）、`normalized_text`、`match_text`（仅汉字，建索引）。

匹配输入 `S = match_text(input)`：

1. 对 `k = len(S)..1` 枚举前缀 `S[:k]`，在 `poem_lines.match_text == S[:k]` 索引上查候选起始行（每行是某作品中的一句）。
2. 对每个候选起始行，在同一作品内按 `line_index` 向后连续拼接 `match_text`，直到拼接结果长度 ≥ len(S)：若恰好等于 S 则命中一个"连续句段"（1..N 句）。
3. 多解时按确定性优先级选一：**句数最少** → **poem_id 最小** → **line_index 最小**。
4. 无命中 → `POEM_NOT_FOUND`。
5. 之后依次检查：令字是否出现在 S 中（否则 `KEYWORD_MISSING`）；是否重复（见 4.4）。

说明：该算法允许玩家提交单句（"床前明月光"）、上下句连写（"床前明月光，疑是地上霜。"）或同一作品内任意连续多句；标点、空白差异不影响匹配；汉字必须完全一致。句间禁止跨作品拼接（自由接诗不等于拼凑）。

### 4.4 重复诗句判定

本局有效提交中：

- 命中句段的规范化文本（`matched_text`）与已有有效提交相同；**或**
- 命中句段内任意一条 `poem_line` 已被本局有效提交使用过（封堵"把用过的短句包进长句再提交"的漏洞）。

满足其一即 `DUPLICATE`。判重仅限同一局；跨局、跨用户不限制。`game_moves` 上用 `(game_id, valid_text_key)` 唯一索引兜底（有效提交写入 `valid_text_key=matched_text`，无效提交为 `NULL`；MySQL/SQLite 唯一索引均允许多个 `NULL`，等价于原 SQLite 部分唯一索引 `(game_id, matched_text) WHERE is_valid=1`）。

### 4.5 提交校验顺序（重要）

`POST /api/games/{id}/submit` 的处理顺序（`game_service.submit_poem`）：

1. JWT 鉴权（401）。
2. 请求体基本校验（game_id、`request_id` 必填、`content` 为字符串；400）。
3. `request_id` 幂等查表：命中直接返回首次响应快照（不重发事件、不写记录）。
4. 游戏存在（404）且当前用户是参与者（403）。
5. **惰性超时检查**：`now > turn_deadline` 且 `PLAYING` → 先统一结算 `TIMEOUT`（当前玩家判负）并广播，然后返回 `{valid:false, error_type:"TIMEOUT", game:<已结束状态>}`。**超时提交不记错题、不写行动记录。** 注意该检查先于"是否当前玩家"：非当前玩家的迟到请求同样触发超时结算（任务书 五.3）。
6. 游戏已结束 → 业务错误 `GAME_NOT_PLAYING`（无副作用）。
7. 非当前行动玩家 → 业务错误 `NOT_YOUR_TURN`（无副作用、不记错题、不判负）。
8. 输入规范化后为空 → 400 校验错误（不判负、不记错题）。
9. 匹配诗句：
   - 未命中 → 错题 `POEM_NOT_FOUND` + `game_moves` 无效记录 + 结算 `INVALID_POEM`。
   - 不含令字 → 错题 `KEYWORD_MISSING` + 无效记录 + 结算 `MISSING_KEYWORD`（若能匹配到诗句则关联 `poem_line_id`）。
   - 重复 → 错题 `DUPLICATE` + 无效记录 + 结算 `DUPLICATE_POEM`（关联命中的 `poem_line_id`）。
   - 以上三种：提交者立即判负，响应 `code=0` + `{valid:false, error_type, error_reason, game:<已结束完整状态>}`。
10. 有效：写 `game_moves`（`is_valid=1`），切换行动玩家，`turn_number+1`，`turn_started_at=now`，`turn_deadline=now+timeout_seconds`（完整重置），广播 `poem_submitted`、`turn_changed`、`countdown_update`，返回新回合信息。

两套枚举务必区分：
- 错题 `mistakes.error_type`：`POEM_NOT_FOUND` / `KEYWORD_MISSING` / `DUPLICATE`。
- 对局 `games.end_reason`：`TIMEOUT` / `RESIGNED` / `INVALID_POEM` / `DUPLICATE_POEM` / `MISSING_KEYWORD` / `PLAYER_DISCONNECTED`（保留，未启用）/ `NORMAL`（保留）。

### 4.6 主动放弃（`resign`）

`POST /api/games/{id}/resign`：顺序同上（鉴权→request_id→幂等→参与者→惰性超时→状态→当前玩家）。仅当前行动玩家且游戏 `PLAYING` 时成功：`loser=user`、`winner=对手`、`end_reason=RESIGNED`，立即结算并广播 `player_resigned` + `game_finished`。重复放弃（不同 request_id）若已是该玩家 RESIGNED 结束 → 幂等返回已结束状态；其他已结束情形 → `GAME_NOT_PLAYING`；非当前玩家 → `NOT_YOUR_TURN`。不改 `winner`/`loser`/`finished_at`。无二次确认由前端负责（确认文案见任务书）。

### 4.7 令字生成与先手

- `keywords.is_playable`：`line_count >= 20`（可由环境变量 `KEYWORD_PLAYABLE_MIN_LINES` 调整）。
- 随机模式：从全部 `is_playable=1` 的可玩令字中用 `secrets.choice` 均匀抽取（库中约 10360 个可玩令字，其中绝大多数字有 20 条以上可答诗句；`月/花/春/风` 等高频字也保留在池中）。
- 自定义模式：房主指定的单字必须存在于 `keywords` 且 `is_playable=1`，否则 `INVALID_KEYWORD`（创建与更新、开局时后端均校验；前端创建/修改表单也通过 `/api/poems/keywords?search=字&playable_only=true` 异步校验，不合法时阻止提交并提示「不在合法令字库中，请重新输入」）。
- 先手：`secrets` 在两名玩家中随机。

### 4.8 人机对战（机器人）

- 机器人是真实 `users` 记录（`is_bot=1`，随机密码不可登录），昵称随机取自风雅名号池（青莲居士、少陵野老、东坡居士、易安居士等 40 余个，重名追加数字后缀）。
- 账号复用与清理：`add_bot_to_room` 在 `bot_pool_lock` 内优先随机复用空闲机器人账号（未坐在任何等待/对局房间且不在 PLAYING 对局中，含仅有历史对局记录的账号）并刷新 `updated_at`，无空闲时才新建；因此用户表规模受并发机器人房间数约束。后台 sweeper 按周期调用 `bot_service.cleanup_inactive_bots`：删除超过 `BOT_INACTIVE_TTL_SECONDS`（默认 24 小时）未活跃且没有任何关联记录（房间成员/房主、对局、行动、错题、幂等记录、投稿诗词）的孤儿机器人账号；被历史对局引用的账号保留用于战绩展示。`BOT_CLEANUP_ENABLED` / `BOT_CLEANUP_INTERVAL_SECONDS` / `BOT_CLEANUP_BATCH_SIZE` 可配；真人离开仅剩机器人的等待房间时房间直接解散并移除机器人成员记录。
- 入口：已取消独立的「人机对战」主页入口。统一由「创建房间」建房，之后在房间等待页由房主点击「邀请机器人」调用 `POST /api/rooms/{id}/add-bot`（仅房主、WAITING、未满员；已有机器人时幂等）→ 机器人入座等待房间；**用户点击「开始游戏」后才进入对局**（与真人房流程一致，先手仍随机）。
- 难度分级：邀请机器人时可选择 `EASY` / `NORMAL` / `HARD`，分别限制机器人每局最多成功作答 3 / 5 / 8 句（`BOT_DIFFICULTY_MAX_MOVES`）；等待房间的 `bot_difficulty` 可在等待页修改，开局时写入 `games.bot_difficulty` 快照。`perform_bot_move` 在机器人回合先统计本局该机器人 `game_moves.is_valid=1` 的数量，达到上限时不再选句，直接走 `resign_game` 主动认输（RESIGNED），真人获胜；无难度/旧数据默认 `NORMAL`。
- 对局结束：结算时移除机器人成员（机器人自动离座）并清空房间 `bot_difficulty`，房间回到 WAITING；点击「再来一局」只复用房间并回到等待页，**不会自动邀请机器人，也不会自动开局**，用户可等待其他玩家或由房主手动邀请机器人后点击「开始游戏」。
- 自动应战：`game_service.schedule_bot_move_if_needed` 在开局与人类每次有效提交后检查：若当前行动玩家为机器人，则 `bot_scheduler.schedule_bot_move` 以 1.5~4 秒随机延时（`BOT_MOVE_DELAY_*` 可配，`BOT_AUTO_MOVE_ENABLED=0` 可关闭）在后台任务中调用 `bot_service.perform_bot_move`：
  1. 复核对局仍 PLAYING、当前玩家为机器人、未超时；
  2. `choose_bot_line` 从 `poem_line_keywords` 索引中随机取一条含本局令字、未在本局使用过的真实诗句：始终排除已用诗句 ID、已用 `matched_text` 以及超出提交长度上限（`MAX_SUBMIT_HANZI`/`MAX_SUBMIT_RAW_CHARS`）的行；分层择优——优先 4~30 汉字且不含 `□ ［ [ （ ( 【` 等念白/校勘标记的干净诗句，其次干净诗句，最后任意合法长度候选；以 `original_text` 作为提交内容；
  3. 走与人类完全相同的 `game_service.submit_poem` 校验/提交/广播路径（同样的规范化、判重、CAS、幂等与 Socket 事件），不享受任何特权；若提交被判 `VALIDATION_ERROR`（如个别超限文本）自动把该句加入排除集合并换句重试（最多 3 次）；
  4. 该令字已无可用诗句（或重试耗尽）时，机器人通过 `resign_game` 主动认输（RESIGNED），避免沉默至超时。
- 机器人落子后若轮到人类则不再调度；人类超时/放弃/游戏结束时机器人任务自动空转退出（状态复核兜底）。
- 与事务的配合：机器人在选句（读事务）结束后先 `db.session.remove()` 释放会话，再进入 `submit_poem`/`resign_game`（可能等待对局锁），避免“持事务等待锁”。

### 4.9 用户投稿诗词与题库索引维护

- 入口：主页「添加诗词」卡片 → 前端 `/poems/mine`（我的诗词页）。表单按 `poems` 表用户可编辑字段设计：诗词标题（title）、作者（author）、朝代（dynasty）、文体（genre）、来源/出处（source）、诗词正文（content）；`normalized_content`、`content_hash`、拆分诗句、令字索引、来源记录、质量标记由服务端生成。页面提供拆分诗句实时预览与逐句长度提示。
- 权限：`poems.created_by_id` 记录投稿者（系统导入作品为 NULL）。`GET /api/poems/mine` 仅列出本人作品；`PUT/DELETE /api/poems/{id}` 仅创建者可用，其他用户与系统作品返回 403/5004，不存在返回 404/5001。
- 索引维护（`poem_service.create_poem / update_poem / delete_poem`，由 `poem_catalog_lock` 串行化）：
  1. 正文按句读标点拆分为 `poem_lines`（每句汉字 ≤80），并校验唯一键 `(title, author, content_hash)`，重复返回 409/5003；
  2. 对每个新增诗句，按去重汉字写入 `poem_line_keywords`，`keywords.line_count` 累加、`is_playable = line_count >= KEYWORD_PLAYABLE_MIN_LINES`（新字自动创建 Keyword 行），因此新增诗词立即可被诗词库检索、普通对局匹配、机器人选句以及自定义令字校验使用；
  3. 修改正文时移除旧诗句/索引并重建，回退旧字计数后累加新字计数；删除时同样回退计数（计数归零保留 Keyword 行并置 is_playable=false），并删除 `poem_sources`；
  4. 修改/删除前将 `game_moves.poem_line_id/end_line_id` 与 `mistakes.poem_line_id` 中指向被移除诗句的引用置空（这些外键本就可空），历史对局的提交文本与错题原始输入仍完整保留；
  5. 自动写入一条 `poem_sources`（source_name=用户投稿、source_type=user_submitted、verification_status=UNVERIFIED、verification_note 记录投稿者与自述来源）。
- 前端：我的诗词页支持添加、编辑（回填表单）、删除（二次确认）、分页列表；诗词库检索结果对用户投稿显示「我的投稿 / 用户投稿」标记，详情显示投稿者、来源与核验信息；主页、导航与诗词库均有入口。

### 4.10 用户头像与个人资料

- 默认头像：不落库，前端 `UserAvatar` 组件按用户名首字 + 稳定哈希配色自动生成，保证同一用户在各页面配色一致；未上传自定义头像或恢复默认后即采用该默认头像。
- 自定义头像：`users.avatar_filename` 保存文件名（NULL 为默认）；`POST /api/users/avatar` 接收 `multipart/form-data`（`avatar`/`file`），按文件头校验 PNG/JPG/WebP/GIF，大小上限默认 2MB（`AVATAR_MAX_BYTES`），以 `u{user_id}_{uuid}.{ext}` 保存至 `AVATAR_UPLOAD_DIR`（默认 `backend/data/avatars/`，已忽略提交）；替换头像或 `DELETE /api/users/avatar` 恢复默认时删除旧文件（清理失败不影响主流程，旧文件名不再被引用）。
- 读取：`GET /api/users/avatars/{filename}` 公开返回图片（文件名白名单校验防目录穿越，`Cache-Control` 长效缓存，文件名每次上传唯一）；所有用户公开信息（认证响应/个人资料/房间成员与房主/大厅/对局玩家/行动记录/历史对手）统一包含 `avatar_url`。
- 错题本清空：`DELETE /api/mistakes` 仅删除当前登录用户全部错题并返回 `{"deleted": n}`，不影响其他用户；前端在错题本页提供「清空错题本」二次确认。
- 提示文案：全部前端页面统一精简为短句，移除重复/冗余引导（如超时说明、侧栏推广、重复状态说明），统一按钮与错误反馈用词。

## 5. 状态机

### 房间 `game_rooms.status`

```
WAITING ──(房主 start，恰好2人)──▶ PLAYING ──(对局结算：移除机器人成员，保留真人成员)──▶ WAITING（复用房间再来一局，不自动开局）
   │
   └──(所有玩家均已离开，房间无剩余真人成员)──▶ 自动解散：房间与成员记录删除，房间号可复用
```

- 房间号复用：`create_room` 在 `room_alloc_lock` 内分配当前未被占用的最小正整数作为 `game_rooms.id`；房间解散删除后其房间号可被后续创建复用，不再依赖自增序列无限增长。
- 房间记录生命周期：对局结束后保留房间用于「再来一局」——结算时在同一事务内移除机器人成员、将房间状态置回 `WAITING`，仍留在房间内的真人成员保留；点击「再来一局」（`POST /api/games/{id}/rematch`）复用同一房间并广播 `rematch_requested`，进入等待页后由房主手动点击「开始游戏」（即使房间内已有两名玩家也不会自动开局）；若对手已离开，房主可手动邀请机器人。无真人剩余时删除 `game_players` 与 `game_rooms` 行；等待房间最后一名玩家离开（或断线宽限/结果页离开自动退出）同样立即删除。`RoomStatus.CLOSED/FINISHED` 仅保留为历史/事件快照兼容值（解散广播中的 `player_left.room` 仍是删除前生成的 `status=CLOSED` 快照），不落库。
- 游戏大厅只展示「恰好 1 人且 WAITING」的房间（`list_rooms` 用分组计数子查询过滤 `count == 1`），已满 2 人、进行中房间均不出现；人机对局结束或对手离开后余下一名真人的房间会作为等待房间展示。
- `WAITING`：可加入、可离开、房主可 update（room_name/timeout_seconds/keyword_mode/custom_keyword）、add-bot 与 start。
- 离开规则（自动解散）：任何成员离开（离开按钮 / 离开等待页 / Socket 断线宽限期后静默离开）时移除其成员记录：
  - 离开者是房主且仍有其他玩家 → **房主自动移交给最早加入的玩家**，房间保持 WAITING；
  - 房间已无剩余成员 → **房间自动解散并删除**（`_leave_locked` 在删除前生成快照用于广播）。
- 离页与断线兜底：等待页 `onBeforeUnmount` 时若仍为成员且未跳转对局/未手动离开，自动调用 leave；Socket 最后一个连接断开后经 `DISCONNECT_ROOM_GRACE_SECONDS`（默认 15s）宽限期检查——若用户已无在线连接且仍在等待房间中则按离开处理（期间重连则跳过）。
- `PLAYING`：配置锁定；成员不可 leave（业务错误，可 resign）；对局事件通过 socket 同步。
- 对局结束（FINISHED）：结算事务内移除机器人成员、保留真人成员，房间回到 `WAITING`；对局历史仍通过 `games.room_name` 快照保留房间名称。结果页展示期间，玩家点击「返回大厅 / 查看游戏记录」、点击浏览器导航或组件卸载时自动调用 leave 离开房间；若所有真人离开，房间删除、房间号释放可复用。
- 双开局：`UPDATE game_rooms SET status='PLAYING' WHERE id=? AND status='WAITING'` CAS；若房间已 PLAYING 且请求者为房主且有进行中对局 → 幂等返回该对局。

### 4.11 诗词库检索性能优化

- 后端 `poem_service.search_poems` 区分 MySQL 与 SQLite：
  - MySQL 下，长度 ≥2 的纯汉字关键词（`q/title/author/content`）先通过 `poems` 的 ngram 全文索引 `ft_poems_search (title, author, content)` 以布尔短语模式（`"关键词"`，多词 AND）缩小候选集，再保留原有列级 `LIKE` 条件做精确校验；SQLite 测试/离线库仍走原 `LIKE` 路径，语义一致；若 MySQL 库尚未执行迁移、缺少全文/覆盖索引，则自动回退到原 `LIKE` / 普通查询路径。
  - 按令字检索在 MySQL 下首次查询会把该令字的作品 ID 升序列表缓存到进程内（`poem_service._filter_id_cache`，LRU 32 项），后续翻页/按令字查句与叠加朝代筛选直接使用缓存/交集；用户投稿新增、修改、删除后清空缓存。
  - 单字 `content` 检索等价转换为按令字检索；按令字筛选作品使用 `poem_line_keywords` 覆盖索引 `(keyword_id, poem_line_id)` 与 `poem_lines` 覆盖索引 `(id, poem_id)`（MySQL 强制指定）完成去重映射，未知令字直接返回空结果。
  - 总数统计使用 `COUNT(poems.id)` 直接查询，避免额外派生表。
- 前端诗词库：搜索、翻页或令字查句发起新请求时通过 `AbortController` 取消尚未完成的旧请求，并用请求序号丢弃过期响应，避免慢请求覆盖最新结果或回退默认列表；加载期间结果区 `aria-busy` 且对旧列表设置 `inert`/`aria-hidden`，不显示自动播报的实时状态提示。
- 相关迁移：`f1a2b3c4d5e6`（`poem_lines` 覆盖索引）、`a7b8c9d0e1f2`（`poems` ngram 全文索引）；`deploy/migrate_sqlite_to_mysql.py` 新建 MySQL 库后会自动补齐两个索引。

### 对局 `games.status`

```
PLAYING ──(settle_game: TIMEOUT/RESIGNED/INVALID_POEM/DUPLICATE_POEM/MISSING_KEYWORD)──▶ FINISHED
```

- 唯一转换，只能发生一次。`settle_game(game_id, reason, now, loser_id=...)` 是唯一结束入口，内部以条件 UPDATE（`WHERE id=? AND status='PLAYING' AND turn_number=?`）判定胜出，rowcount=0 表示已被并发结算，直接放弃（不覆盖任何字段、不重复广播）。
- 结算字段：`winner_id`、`loser_id`、`end_reason`、`finished_at`、`status=FINISHED`。
- 断线不判负（`PLAYER_DISCONNECTED` 仅保留枚举值，规则未启用）；断线玩家靠回合超时兜底；重连后 `state_sync` 恢复。

## 6. 计时与超时（服务器唯一可信时间）

- 统一使用 UTC aware datetime；`utils/clock.py` 提供 `utcnow()` 与测试可注入的 `set_now_provider()`。
- 超时谓词全系统唯一：`now > turn_deadline`（严格大于；恰好等于截止时刻的提交仍有效）。sweeper 查询条件 `turn_deadline < :now`。
- **机制 A（惰性检查）**：任何触及对局的读写（submit、resign、GET 对局详情、GET 我的对局列表、socket 重连快照）先执行 `settle_expired_game(game, now)`；超时即先结算 TIMEOUT 再继续处理（迟到提交必被拒绝，即使定时器延迟）。
- **机制 B（sweeper）**：应用启动时（`run.py` 或 gunicorn 导入 WSGI app 且 `SWEEPER_ENABLED=1`）启动守护绿色线程，每 0.5s 调用 `game_service.sweep_expired(utcnow())`：查出所有到期 PLAYING 对局逐局结算并广播；同时按 `BOT_CLEANUP_INTERVAL_SECONDS` 周期调用 `bot_service.cleanup_inactive_bots()` 清理不活跃孤儿机器人账号。sweeper 自身也走 `settle_game` 的条件 UPDATE，天然幂等、可重入。
- 定时器只是体验优化，不是正确性依赖。
- 每回合有效提交后完整重置倒计时（`turn_deadline = now + timeout_seconds`，不沿用剩余时间）。

## 7. 并发控制与幂等

### 7.1 并发

- 全部写操作在数据库事务内完成；运行期默认使用 MySQL 8（InnoDB、utf8mb4/utf8mb4_unicode_ci，PyMySQL 驱动；引擎配置 `pool_pre_ping=True`、`pool_recycle=3600`、`connect_timeout=10`）。并发控制基于 **InnoDB 事务 + 进程内分段锁 + 条件 UPDATE（CAS）**：读写事务由 SQLAlchemy 会话管理，唯一约束/外键与行锁保证原子性；分段锁减少同房间/同对局竞争，正确性最终由条件 UPDATE 的 rowcount 与数据库约束保证。
  - SQLite 兼容层保留用于自动化测试与临时切换（`DATABASE_URL=sqlite:///...`）：连接配置 `journal_mode=WAL`、`busy_timeout=15000`、`foreign_keys=ON`、`check_same_thread=False`，pysqlite 连接事件将 `isolation_level` 设为 `None`，事务策略为**按需写事务**（`app/extensions.py`，仅对 `sqlite3.Connection` 生效，MySQL 连接上自动跳过）：逻辑事务开始时不发 `BEGIN`，读语句自动提交不占锁，事务内首条写语句前执行 `BEGIN IMMEDIATE`。
  - 锁顺序约定：业务代码在等待对局/房间分段锁之前应先结束当前数据库会话（如 `db.session.remove()`）；sweeper、重连快照、`list_my_games` 的惰性结算与机器人选句均已遵守；所有业务锁均在首次查询前获取。
  - 机器人随机选句按方言生成随机排序：MySQL 使用 `RAND()`，SQLite 使用 `RANDOM()`。
- 分段锁 `utils/locking.py`：64 把可重入锁 `threading.RLock`，按 `("room", id)` / `("game", id)` / `"poem:catalog"` / `"bot:pool"` / `"room:alloc"` 取模（同一协程内允许嵌套获取，如提交持有对局锁后再进入结算）；gevent 下 monkey patch 后为协程安全锁。锁只用于串行化减少竞争，**正确性保障是事务内的条件 UPDATE（CAS）**：
  - 开局：`rooms.status` CAS + `UNIQUE(room_id, user_id)`。
  - 提交：`UPDATE games SET current_player_id=?, turn_number=turn_number+1, turn_started_at=?, turn_deadline=? WHERE id=? AND status='PLAYING' AND turn_number=? AND current_player_id=?`，rowcount 必须为 1，否则按"已被并发提交/结束"处理：重读游戏状态，已结束返回对应业务结果，否则返回 `NOT_YOUR_TURN`/重试幂等。
  - 结算：`UPDATE games SET status='FINISHED', winner_id=?, loser_id=?, end_reason=?, finished_at=? WHERE id=? AND status='PLAYING'`，rowcount=1 的请求才写后续记录并广播。
- 同一回合只能成功一次、一局只能结束一次、胜负不可覆盖。
- 并发的典型场景：同回合双方同时提交（只有当前玩家 CAS 成功）；提交与放弃同时（同一局锁串行 + 状态 CAS）；放弃与超时同刻（`now > deadline` 定归属，若已超时则先 TIMEOUT 结算，放弃请求得到已结束结果）；两个结束请求同时到达（CAS 只有一个成功）；重复点击/网络重试（幂等表）。
- 单进程内锁 + 数据库 CAS 已保证正确；多进程部署的广播一致性限制见 §9。

### 7.2 幂等（`idempotency_records`）

- submit/resign 请求必须携带客户端生成的 `request_id`（UUID 字符串，1~64 字符）。
- 表：`idempotency_records(user_id, request_id UNIQUE, endpoint, game_id, response_json, created_at)`，唯一约束 `(user_id, request_id)`。
- 处理：在任何前置条件检查之前按 `(user_id, request_id)` 查表，命中直接返回存下的响应快照（不重复写行动/错题，不重复广播）。
- 只有"改变状态或结束游戏的请求成功提交"才写记录（含结束类响应）；提交事务与业务写在同一事务中；若并发插入撞唯一约束，回滚后重读该记录并返回其响应。
- 不同请求（不同 request_id）独立提交相同错误内容 → 各自生成错题记录（不以 user_id+内容 做唯一约束）。
- 超时/主动放弃不是错误诗句，不写入错题本。

## 8. 实时通信（Socket.IO）

- `connect(auth={token})`：校验 JWT（含吊销与版本）、加载用户；失败拒绝连接。登记 `user_sids[user_id]`。自动加入：其处于 WAITING 的房间频道 `room:{room_id}`、进行中对局频道 `game:{game_id}`，并推送 `state_sync`。
- 客户端事件：
  - `join_room {room_id}`：校验是该房间成员/对局参与者后加入 `room:{room_id}`，回推 `state_sync`（含房间快照；若该房间对应对局进行中，另含对局快照与 `countdown_update`）。
  - `leave_room {room_id}`：退出频道（仅停止接收推送，不改变业务状态；业务离开走 REST）。
- 服务端事件（均在事务提交后、事务外广播；payload 均带 `server_time_ms`）：

| 事件 | 频道 | 关键字段 |
|---|---|---|
| `room_updated` | room | room 快照 |
| `player_joined` | room | room_id, player{id,username}, room |
| `player_left` | room | room_id, user_id, room |
| `rematch_requested` | room | room_id, room（复用房间进入等待状态，客户端据此回到等待页）, requested_by |
| `game_started` | room | game_id, room_id, room_name, keyword, players, player1, player2, current_player_id, timeout_seconds, turn_number, turn_started_at, turn_deadline, turn_deadline_ms, started_at |
| `poem_submitted` | game | game_id, move（提交者、原文、matched_text、display_text、poem{title,author,dynasty}、poem_line_id、line_count、turn_number、submitted_at）, next_player_id, current_player_id, turn_number, turn_deadline, turn_deadline_ms |
| `poem_rejected` | game | game_id, player_id, error_type, error_reason, submitted_text, game_finished:true |
| `turn_changed` | game | game_id, previous_player_id, current_player_id, turn_number, turn_deadline, turn_deadline_ms |
| `countdown_update` | game | game_id, current_player_id, turn_number, turn_deadline, turn_deadline_ms（开局/回合切换/重连时发送） |
| `game_timeout` | game | game_id, loser_id, winner_id, end_reason:"TIMEOUT", finished_at, game（完整已结束对局） |
| `player_resigned` | game | game_id, loser_id, winner_id, end_reason:"RESIGNED", finished_at, game |
| `game_finished` | game | game（完整已结束对局：id, room, keyword, players, winner_id, loser_id, end_reason, started_at, finished_at, duration_seconds, moves[]） |
| `state_sync` | 单播 | room/ game 快照（重连同步） |

- 开局时服务器通过 `user_sids` 将双方所有在线连接加入 `game:{game_id}`。
- 时间格式：ISO8601 UTC 字符串（`...Z`）+ `*_ms` epoch 毫秒（`server_time_ms`、`turn_deadline_ms`）；前端以 `offset = server_time_ms - Date.now()` 校准本地倒计时，归零后仅禁用输入并等待服务器结算事件，绝不本地判定胜负。
- 连接安全：频道加入前做身份与成员校验，不能通过篡改 room_id/game_id 监听他人对局；重复连接允许多 sid 并登记，`disconnect` 清理。成员通过 REST 离开房间时，服务器将其全部在线连接移出 `room:{room_id}` 频道；房间解散时关闭该房间频道，避免房间号复用后旧连接收到新房间事件。
- `user_sids` 为进程内内存结构，假设单进程（见 §9）。

## 9. 部署形态与扩展性说明

- 开发：`python run.py`（内部 `socketio.run(app, ...)`，gevent）。
- 生产（Linux）：`gunicorn -k gevent -w 1 --worker-class gevent -b 127.0.0.1:5000 run:app`，Nginx 反向代理 `/`、`/api`、`/socket.io`（WebSocket Upgrade），systemd 托管，HTTPS 由 Nginx/Let's Encrypt 终止。详见 `deploy/` 与 `docs/DEPLOYMENT.md`。
- 为什么单 worker：`user_sids`（Socket.IO 连接映射）、分段锁、sweeper 均为进程内状态，假设单进程；数据库已迁移至 MySQL，不再受 SQLite 单写者限制，但多进程仍需共享状态与消息队列改造。单进程 gevent 可支撑本项目规模的并发连接。
- 多进程演进路径（文档级）：引入 Redis 作为 Socket.IO message_queue 与共享状态（`user_sids`、连接计数、sweeper 分布式锁）；必要时用 MySQL `SELECT ... FOR UPDATE` 行锁替代进程内分段锁；条件 UPDATE CAS 语义在 MySQL/SQLite 通用；唯一约束已在模型与迁移层跨方言兼容（`valid_text_key` 唯一索引、CheckConstraint、utf8mb4 键长）。

## 10. 数据采集管道概览

详见 `docs/DATA_SOURCES.md` 与 `docs/DATA_QUALITY.md`。流程：下载原始数据（稀疏 clone，保存原样）→ 解析导入（作品 + 来源记录，幂等分批）→ 规范化（不改原文）→ 拆句（保留顺序/标点，生成 match_text）→ 令字索引（全汉字多对多）→ 质量校验（异常打标不删除）→ 导入报告（JSON + Markdown）。脚本位于 `backend/scripts/`，可重复执行。数据管道以 SQLite 作为离线暂存库（临时 `DATABASE_URL=sqlite:///...`），先构建 chinese-poetry 诗/词/曲数据，再通过 `download_poetry1.py` / `import_poetry1.py` 导入 xu-520/Poetry-1 并按简繁归一正文去重合并，随后统一规范化、拆句、重建令字索引并校验；构建完成后通过 `deploy/migrate_sqlite_to_mysql.py` 分批迁入 MySQL 生产库。

## 11. 前端架构要点

### 11.0 界面设计规范（UI/UX Pro Max 技能）

- 已安装 Claude Code 插件市场的 UI/UX Pro Max 技能（`ui-ux-pro-max@ui-ux-pro-max-skill`，MIT，Snyk 等评为 UI/UX 类第一），并用其检索本项目适用的设计建议：E-Ink / Paper 宣纸质感风格、中文衬线（Noto Serif SC + 无衬线正文）字体搭配、以及表单/空状态/加载反馈/触控目标/可见焦点/减少动态效果等 UX 准则。
- 设计落地：`frontend/src/assets/styles/main.css` 定义统一设计令牌（宣纸底/墨色/朱砂/鎏金语义色、间距/圆角/阴影、Element Plus 主题变量映射）、宣纸纹理背景、粘性墨色导航、可见 `:focus-visible` 焦点环、移动端响应式布局（导航横向滚动、表单/表格自适应）与 `prefers-reduced-motion` 降级；全部页面（登录、注册、首页、大厅、创建房间、房间等待、对战、结果、错题本、游戏记录、个人中心、诗词库、我的诗词）统一换用 SVG 图标（不再使用 emoji 作为图标）、更清晰的层级与空状态引导，保留原有业务交互与可访问性文案。

- `stores/auth.js`：token 持久化 **sessionStorage**（按标签页隔离，同一浏览器不同标签页可同时登录两个账号互不覆盖；此前使用 localStorage 时第二个标签页登录会覆盖第一个标签页的 Token，导致房主点击「开始游戏」以错误身份请求而 403 无反应）；axios 拦截器自动带 `Authorization: Bearer`；401 清登录态并跳转登录页。
- `utils/socket.js`：单例 socket，`auth.token` 连接；断线自动重连（Socket.IO 内建），`connect` 事件后重新 `join_room`；事件监听统一注册/注销。
- `composables/useCountdown.js`：基于服务器时间偏移与 `turn_deadline_ms` 计算剩余秒数；`<10s` 高亮；归零显示"等待服务器判定"并禁用提交。
- 路由守卫：除登录/注册外均需登录。
- 页面：Login、Register、Home、Lobby、CreateRoom、RoomWaiting、GameBattle、GameResult、Mistakes、History、Profile、PoemLibrary（见 docs/API.md 对应接口）。
