# 测试报告（TEST_REPORT）

- 报告日期：2026-12-16（2026-12-17 补充 MySQL 迁移验证；2026-12-19 补充 Poetry-1 扩充、机器人账号清理与诗词库搜索修复/性能优化）
- 测试环境：Windows 11 Pro for Workstations；Python 3.12.8；Node v26.15.0 / npm 11.21.3；
  Flask 3.1.3 / Flask-SQLAlchemy 3.1.1 / SQLAlchemy 2.1.10 / Flask-SocketIO 5.7.3 / gevent 26.9.0；
  MySQL 8.4.9 / PyMySQL 1.1.3 / cryptography 51.0.1；
  Vue 3.5 / Vite 8.4.4 / Element Plus 2.14 / Pinia 4.1 / Vue Router 5.7 / axios 1.7.9 / socket.io-client 4.8；
  测试数据库：每测试独立临时 SQLite 文件；运行期与真实数据联调：MySQL 8 `feihualing` 库（数据由 `backend/data/feihualing.db` 迁移，最终 1,012,503 部作品、11,376,746 条诗句）。

## 1. 自动化测试（pytest）

命令：`cd backend && .venv/Scripts/python.exe -m pytest tests/ -q`

**结果：154 passed, 0 failed**

| 测试文件 | 用例数 | 覆盖内容 |
|---|---|---|
| test_auth.py | 10 | 注册（成功/重复用户名/各类校验）、登录（成功/错密码/不存在）、Token 缺失/无效/过期/吊销、登出、改密（原密码错误/规则/旧 Token 失效/新旧密码登录） |
| test_text_norm.py | 9 | 输入规范化（空白/全半角/标点差异、不改汉字、繁简不转换）、拆句、纯标点过滤 |
| test_poems_api.py | 15 | 诗词搜索（题名/作者/朝代/内容/令字/分页/LIKE 转义）、令字列表与可玩标识、按令字查句、作品详情与来源、**精确匹配算法**（单句/上下句/标点空白变体/三句/不连续/跨作品/句中截取/错字/繁简/最短句段与 poem_id 平局规则） |
| test_poem_management.py | 6 | 用户投稿权限与鉴权；添加诗词字段校验（标题/作者/朝代/文体/来源/正文拆分/单句长度/重复作品 5003）；自动建诗句、来源与令字索引并更新 `line_count/is_playable`（新字创建、阈值达成成为合法令字）；诗词库检索与详情 `created_by/can_manage`、「我的投稿」隔离；修改（仅本人/系统作品拒绝 5004、部分更新、正文重建索引与旧字回退、重复冲突、失败不破坏原数据）；删除（回退索引、解除对局行动/错题本外键引用且历史仍可读、重复删除 5001）；**新增诗句在真实对局中有效提交并被机器人自动应战使用** |
| test_rooms.py | 18 | 建房（名称/超时 30~120/自定义令字含「不在合法令字库中」校验）、加入（成功/满员/重复幂等/不存在/已开局/已结束或已解散房间 404）、开局（房主/人数/随机令字/双开局幂等）、修改配置（房主/开局后拒绝）、离开（普通/房主解散并删除房间/对局中拒绝/重复离开 404）、房间列表（仅 1 人 WAITING、已满/进行中/已删除不展示、无 status 筛选、分页/can_join）、**对局结束保留 room_name 快照且房间与成员记录删除** |
| test_game_rules.py | 18 | 对局初始载荷、有效单句与上下句提交（作者/题目/展示文本）、标点空白差异、三句连续、每回合倒计时完整重置、POEM_NOT_FOUND / KEYWORD_MISSING / DUPLICATE 三类判负与错题字段、标点差异判重、拆段复用判重、跨局可用同句、错字/繁体不模糊匹配、非当前玩家/已结束/非参与者无副作用、空输入与超长输入不判负、缺 request_id、对局详情与历史（my_result） |
| test_timeout.py | 11 | 30s/120s 超时、恰好截止时刻仍有效、sweeper 立即判负且不重复结算、**超时后提交被拒绝（先结算 TIMEOUT、不记错题不写行动）**、非当前玩家迟到请求触发超时、定时器延迟时读取详情/历史同样惰性结算、超时后放弃不覆盖、关闭浏览器照样超时、成功作答后下一玩家超时判负、game_timeout/game_finished 事件次数 |
| test_resign.py | 8 | 当前玩家放弃结算（winner/loser/finished_at/duration）、非当前玩家/已结束/不存在/非参与者拒绝、同 request_id 重放、双点击不同 request_id 幂等、放弃后提交拒绝、**放弃与超时同刻（超时优先，不产生 RESIGNED）**、缺少 request_id |
| test_mistakes.py | 10 | 三类错误自动记录与字段校验、筛选（令字/错误类型/组合/非法参数）、详情含关联诗句、用户隔离（列表/详情/删除越权均 404 4001）、分页（时间倒序）、删除、**清空全部错题（仅本人、返回删除条数、重复清空幂等、不影响他人）**、**重试幂等（错题/行动/幂等记录/结束广播均只一次）**、有效提交重放返回原结果（对手已落子亦不改变）、不同请求同内容生成多条错题、超时/放弃不记错题 |
| test_users_stats.py | 4 | 个人资料、初始统计、混合对局后胜/负/胜率/有效提交/错题数、进行中对局不计入统计、未登录 401 |
| test_avatar.py | 3 | 头像上传（PNG 文件头识别、存储与公开读取）、profile/me/登录响应、房间/大厅/对局/历史公开用户信息带 `avatar_url`；二次上传替换并删除旧文件；恢复默认头像（清空字段、删文件、旧地址 404、幂等）；未登录/未选文件/空文件/非图片/超过大小上限校验；其他用户头像互不影响 |
| test_manage_users.py | 4 | 用户管理脚本：添加用户校验与哈希密码登录、查询与列表格式化（用户名/ID 查找）、修改密码递增 token_version 且旧 Token 失效、删除无关联用户；删除有关联数据用户（级联清理对局/行动/错题/等待房间，保留投稿诗词并解除归属，不影响其他用户）；向导交互全流程（添加→列表→改密→确认删除→无效菜单→退出）；取消删除与未找到用户提示 |
| test_sockets.py | 9 | 无效/吊销 Token 拒绝连接、连接即推 state_sync、房间/对局事件全链路（game_started → poem_submitted/turn_changed/countdown_update → poem_rejected/game_finished）、resign/timeout 事件广播、join_room 权限（非成员 action_error）与快照、leave_room 停止推送、**重连收到进行中对局快照与倒计时**、同一用户多连接均能收到事件 |
| test_room_lifecycle.py | 4 | 房主离开→房主自动移交（新房主获得房主权限、前房主失权）；访客离开后房主离开→房间自动解散并删除（DB 无房间/成员行，GET 404/2001）；断线宽限清理尊重在线连接（有连接不清理/无连接移出/房主断线解散删除/重复调用 False）；真实 Socket 断开→宽限期后自动离开→双方都断开→房间记录删除 |
| test_bot.py | 16 | 邀请机器人入座（随机风雅昵称/机器人标识/幂等不重复）；权限与状态（非房主 403、不存在 404、满员 2002、已开局 2003、未登录 401）；昵称唯一且来自名号池；人类先手→提交→机器人自动选句有效作答→轮回人类；机器人先手自动落子；非机器人回合/已结束不动作；多轮无重复应战→候选耗尽后主动认输(RESIGNED)；调度钩子仅在机器人回合触发；**真实计时器自动落子**（人类提交后与机器人先手开局两条调度路径）；**选句避免 □ 等念白/校勘标记行并排除超长候选（MAX_SUBMIT_HANZI/MAX_SUBMIT_RAW_CHARS）**；**候选全部超限时主动认输**；**校验失败（超长文本）自动排除并换句重试（最多 3 次）**；**空闲机器人账号复用与真人离开后仅剩机器人房间自动解散**；**定时清理仅删除超期无关联孤儿机器人、保护等待/对局/历史战绩关联账号、保留未超期账号并支持批量上限** |
| test_concurrency.py | 9 | 见下表（真实线程 + Barrier 并发） |

### 并发测试明细（test_concurrency.py，9 项全过）

| 用例 | 场景 | 断言要点 |
|---|---|---|
| test_same_turn_concurrent_double_submit | 同回合当前玩家并发两条不同诗句 | 恰 1 成功 + 1 × 3004；仅 1 条有效行动；回合+1 |
| test_both_players_concurrent_submit ×3 轮 | 双方同时提交有效诗句 | 每回合至多一次成功；行动交替；`turn_number == 1 + 成功数`；状态一致 |
| test_timeout_and_submit_race ×3 轮 | 超时 + 提交 + 读详情 + sweeper 并发 | game_finished/game_timeout 各恰 1 次；TIMEOUT 判负；提交被拒；无错题/行动 |
| test_resign_and_submit_race ×5 轮 | 放弃与提交并发 | 两种串行结果均合法：或 RESIGNED 无有效行动，或提交成功且放弃得 3004；无重复结算 |
| test_timeout_and_resign_race | 超时 + 放弃 + sweeper + 读详情并发 | 必为 TIMEOUT（非 RESIGNED），单次广播，放弃请求 409/3003 |
| test_concurrent_duplicate_resign_requests | 同一玩家两个放弃请求同时到达 | 仅结算一次，两个请求均幂等返回 resigned |
| test_concurrent_retry_same_request_id_submit | 同 request_id 重试并发到达 | 响应完全一致；仅 1 条行动 + 1 条幂等记录 |
| test_concurrent_room_join_last_slot | 两人争抢房间最后一个名额 | 恰 1 成功 + 1 × 2002；房间人数 2 |
| test_concurrent_double_start_same_room | 房主双击开始 | 两个请求返回同一 game_id；仅 1 局 |

> 并发正确性的根基：事务内条件 UPDATE（CAS）+ InnoDB 事务/行锁 + 进程内分段可重入锁 + 幂等记录表（SQLite 测试模式下另启用按需写事务钩子，首条写语句前 `BEGIN IMMEDIATE`），
> 详见 docs/ARCHITECTURE.md §7。

### MySQL 迁移与运行验证（2026-12-17）

- **环境**：MySQL 8.4.9（Windows 服务 `MySQL84`，数据库 `feihualing`，`utf8mb4 / utf8mb4_unicode_ci`，InnoDB）；驱动 PyMySQL 1.1.3 + cryptography 51.0.1。
- **Alembic 全新迁移**：在空 MySQL 库执行 `flask --app run db upgrade`，迁移链 `3efed27f63b5 → 4b36355cd1e0 → c8a1f0d2e3b4 → e5b7c9d1a2f3 → a1b2c3d4e5f6 → b2c3d4e5f6a7 → c3d4e5f6a7b8` 全部成功，生成 14 张业务表 + `alembic_version`；与模型 `metadata.create_all` 结构逐表比对一致（仅列顺序、索引顺序与 MySQL 自动外键名等展示差异）。
- **MySQL 兼容性修复**：
  - `game_moves` 原 SQLite 部分唯一索引改为 `valid_text_key` 列 + `(game_id, valid_text_key)` 唯一索引（迁移 `b2c3d4e5f6a7`），回填旧有效提交 106 条，唯一性校验通过；
  - `poem_lines.match_text` 历史数据最长 123 字符（SQLite 不校验 VARCHAR 长度），MySQL 严格模式报 `Data too long`，模型与迁移 `c3d4e5f6a7b8` 放宽至 `VARCHAR(255)`；
  - 机器人随机选句按方言使用 `RAND()`（MySQL）/ `RANDOM()`（SQLite）；
  - `c8a1f0d2e3b4` 删除 `games.room_id` 外键时 MySQL 分支通过 inspector 查询自动命名外键名。
- **数据迁移脚本**（`deploy/migrate_sqlite_to_mysql.py`）：
  - `--dry-run`：正确列出 14 张表与 6,483,955 行计划；
  - 首次完整迁移：14 张表全部复制成功，其中 `poems=91,002`、`poem_lines=974,405`、`poem_line_keywords=5,314,770`，逐表行数校验一致，写入 `alembic_version=c3d4e5f6a7b8`，用时 96.0 秒；
  - `--overwrite` 重跑：清空并重新迁移成功（101.4 秒）；
  - 非空目标库未加 `--overwrite` 时正确拒绝并列出非空表；目标库缺失列/列长度不足时拒绝并提示升级表结构。
- **运行期联调（真实 MySQL 数据）**：
  - 后端 `run.py` 默认连接 MySQL 启动，执行 `tests/e2e_two_players.py` 全部通过（exit 0）：双账号注册登录、Socket.IO、建房/加入/开局、真实诗句有效提交与判重、KEYWORD_MISSING 错题、随机令字、放弃、真实 30 秒超时 sweeper、历史/统计/诗词库检索与来源核验、人机对战机器人自动应战、登出 Token 失效；
  - `tools/run_local.py` 数据库检查返回 `OK`（`poems=91002`）；
  - `scripts/manage_users.py` 在 MySQL 上删除测试用户并级联清理对局/行动/错题/幂等记录正常，删除后数据恢复迁移基线（users=89、games=80、moves=128、mistakes=16、idempotency_records=180）。
- **SQLite 兼容回归**：`pytest tests/ -q` 仍为 **154 passed**（每测试独立临时 SQLite 文件，测试通过 `SQLALCHEMY_DATABASE_URI` 覆盖为 SQLite，验证模型与业务逻辑对方言兼容）。

### 全量诗词（诗/词/曲）扩充与迁移验证（2026-12-18）

- **范围**：补齐 chinese-poetry 仓库全部诗、词、曲数据（1,256 个数据文件：全唐诗、唐诗三百首、全宋诗 255 文件、唐诗补录、御定全唐詩 900 卷、水墨唐诗、全宋词、宋词三百首、花间集、南唐二主词、元曲、诗经、楚辞、曹操诗集、纳兰性德）；按用户要求剔除蒙学（含千字文/三字经/古文观止等）、四书五经、论语、幽梦影等非诗、词、曲文集。
- **数据结果（chinese-poetry 范围调整后、Poetry-1 导入前）**：原始记录 389,087 → 入库 385,611 部作品、389,077 条来源记录、3,587,538 条诗句、14,167 位作者、14,017 个汉字（可玩令字 8,394）、20,507,075 条诗句↔汉字关联；异常 363 部；导入失败 0。文体分布：诗 352,277、词 21,915、曲 11,049、诗经 305、楚辞 65。后续 Poetry-1 合并后的最终题库数据见下文“Poetry-1 扩充与去重验证”。
- **范围清理**：从 SQLite 与 MySQL 同步移除 1,025 部非诗/词/曲作品（蒙学 770、四书五经 16、论语 20、幽梦影 219）及其 57,384 条诗句、270,776 条关联、1,098 条来源记录，并重建令字索引与统计；验证表 `poems` 中已无上述数据集来源记录。
- **MySQL 兼容性补充**：
  - 全量诗词中整卷长文最长 25,468 字符（UTF-8 约 7.2 万字节）超过 MySQL TEXT 64KB 上限，模型与迁移 `d4e5f6a7b8c9` 将 `poems.content` / `normalized_content` 放宽为 `MEDIUMTEXT`（SQLite 仍为 TEXT）；
  - 20.5M 关联表下机器人原 `ORDER BY RAND()` 选句耗时约 17 秒导致 E2E 等待超时：新增迁移 `e5f6a7b8c9d0` 将 `poem_line_keywords` 索引扩展为覆盖索引 `(keyword_id, poem_line_id)`，并将机器人选句改为覆盖索引随机偏移抽样（MySQL 路径；SQLite 回溯查询保留），抽样后单次选句降至毫秒级，E2E 人机对战通过；
  - Alembic 全链（至 `e5f6a7b8c9d0`）在全新 SQLite 与全新 MySQL 空库均验证通过。
- **MySQL 全量迁移**：迁移脚本完整迁移 14 张表、25,214,613 行（含随后剔除的非诗/词/曲数据），逐表校验一致并写入 `alembic_version`，用时 653.4 秒；按诗/词/曲范围清理后最终 MySQL 数据与 SQLite 一致：`poems=385,611`、`poem_lines=3,587,538`、`poem_sources=389,077`、`keywords=14,017`（可玩 8,394）、`poem_line_keywords=20,507,075`、`import_runs=37`、`alembic_version=e5f6a7b8c9d0`。
- **运行期联调（最终 MySQL 数据）**：
  - `tests/e2e_two_players.py` 全部通过（exit 0），含真实 30 秒超时、随机令字与人机对战（机器人自动应战成功）；
  - 新增数据对局冒烟：使用《全宋诗》首篇宋太祖《日詩》诗句「逐却殘星趕却月。」在自定义令字「月」对局中提交，判定有效且返回作品《日詩》/宋太祖；《幽梦影》《论语》《千字文》等已无对应作品记录；
  - 验证后清理测试用户，MySQL 恢复业务基线（users=89、games=80、game_moves=128、mistakes=16、idempotency_records=180、rooms=0）；
  - `pytest tests/ -q` 全量 **154 passed**。

### 机器人账号清理验证（2026-12-19）

- **复用与防膨胀**：`add_bot_to_room` 优先复用空闲机器人账号，仅当无空闲时才新建；实时并发等待房间仍获得不同机器人昵称。真人离开仅剩机器人的等待房间时房间自动解散并删除成员行，机器人转为空闲。
- **定时清理**：sweeper 按 `BOT_CLEANUP_INTERVAL_SECONDS` 周期调用 `cleanup_inactive_bots`，删除超过 `BOT_INACTIVE_TTL_SECONDS` 未活跃且无任何房间/对局/行动/错题/幂等/投稿关联的机器人账号；有历史对局的机器人账号保留以保证「游戏记录」对手信息完整。MySQL 实测清理查询（`EXISTS` + `FOR UPDATE SKIP LOCKED`）与空闲机器人复用查询均可执行，现有 30 个有历史记录的机器人账号全部保留（`removed=0`）。
- **回归验证**：`pytest tests/ -q` → **154 passed**（新增 test_bot 3 项）；前端 `npm run build` 成功。

### 诗词库搜索修复与性能优化验证（2026-12-19）

- **取消自动播报**：移除诗词库页面的 `role="status"` / `aria-live` 实时播报区域及「正在搜索」「搜索完成，共找到 N 部/条结果」等文本；保留视觉加载文案「正在搜索…」。加载期间结果区仍通过 `aria-busy` 与 `inert` / `aria-hidden` 对屏幕阅读器隐藏旧列表，避免浏览未经搜索过滤的内容。
- **无结果与竞态处理**：搜索/翻页/令字查句使用请求序号丢弃过期响应，并通过 `AbortController` 取消旧请求；无结果时保留筛选条件并显示「没有找到符合条件的作品」，失败时显示「搜索失败：...」与重试按钮，不再回退到未经搜索过滤的默认列表。
- **检索性能优化**：
  - 迁移 `f1a2b3c4d5e6`：`poem_lines` 新增覆盖索引 `ix_poem_lines_id_poem (id, poem_id)`；迁移 `a7b8c9d0e1f2`：MySQL `poems` 新增 ngram 全文索引 `ft_poems_search (title, author, content) WITH PARSER ngram`（SQLite 跳过）。本机 1,012,503 作品上创建全文索引约 15 分钟（2GB buffer pool 下实测）。
  - `search_poems` MySQL 路径：长度 ≥2 的纯汉字关键词先走全文短语预过滤，再保留原 `LIKE` 条件做精确校验；单字 `content` 转按令字检索；按令字（可叠加朝代）走作品 ID 升序缓存快速路径；令字 + 文本条件先取全文候选 ID 再与令字 ID 求交集；索引缺失时自动回退原 `LIKE` 路径。
  - `lines_by_keyword`（令字查句）：总数改走 `poem_line_keywords` 覆盖索引计数，当前页先按覆盖索引取诗句 ID 再回表取作品摘要，兼容 MySQL 不支持 `LIMIT` 子查询的限制。
  - 前端新增请求中止与序号校验，避免慢请求覆盖最新结果。
- **实测（MySQL 8.4.9，1,012,503 作品）**：`title=静夜思` 7.29s → 0.034~0.038s；无结果标题查询 >5s 超时 → 0.004~0.010s；`author=李白` 1.53s → 0.19s（2GB buffer pool）/0.73s（128MB）；`content=床前明月光` >5s → 0.075~0.084s；`q=王维` → 0.054~0.159s；令字查句 `lines_by_keyword("月")` 0.061s；`keyword=月` 首次 2.23s（2GB）/5.16s（默认 128MB），命中进程缓存后 0.002~0.004s；`keyword=月&dynasty=唐` 0.29s 首次/0.02s 缓存；`keyword=月&author=李白` 0.04s。结果数与原始 `LIKE` 查询一致（静夜思 12、李白 2467、王维 458、床前明月光 4；`keyword=月` 209791 部作品）。
  - 默认 `innodb_buffer_pool_size=128MB` 下首次按令字聚合仍偏慢，部署文档已建议 ≥1GB；本次验证结束后已恢复 MySQL 默认 buffer pool 设置。
- **回归验证**：`pytest tests/ -q` → **154 passed**；临时 SQLite 执行完整 Alembic 迁移链升级到 `a7b8c9d0e1f2` 成功（`ix_poem_lines_id_poem` 存在、全文索引按方言跳过）；前端 `npm run build` 成功。

### Poetry-1 扩充与去重验证（2026-12-18）

- **数据源**：xu-520/Poetry-1 @ `0039c6937cd4bfcf16293521eb9fc2a890d6bd3b`（MIT；34 个 UTF-8 BOM CSV，列：题目/朝代/作者/内容，另含 `cipai_2.txt` 词牌表），浅克隆到 `backend/data/raw/poetry-1/` 并生成 `data/raw/poetry1_manifest.json`。
- **去重方法**：以 OpenCC t2s 简繁归一后的纯汉字正文指纹（`extract_hanzi` → `t2s`）作为正文去重键，辅以规范化 `(题目, 作者, 正文)` 三元组选择归并目标；与现有题库重复时为既有作品追加 `Poetry-1` 来源记录而不新增作品；数据集内部按正文指纹去重并补来源；上游损坏行（CSV 引号/换行导致内容为空）跳过不导入。
- **导入结果**：原始 853,389 行，损坏跳过 7 行，与现有题库重复 226,388 行（规范化三元组完全一致 122,571 行 + 仅正文相同 103,817 行），Poetry-1 内部重复 102 行，新增作品 **626,892 部**（诗 557,951、词 62,178、曲 6,770），新增来源记录 **853,284 条**，失败 0；导入耗时 173.9 秒（含为 385,611 部既有作品构建简繁归一索引）。
- **合并后题库（最终）**：
  - `poems` 1,012,503（诗 910,219、词 84,095、曲 17,819、诗经 305、楚辞 65）
  - `poem_lines` 11,376,746；含诗句作品 1,012,153；作者 33,891
  - `poem_sources` 1,242,361（chinese-poetry 389,067 + Poetry-1 853,284 + wikisource 10）
  - `keywords` 16,756（可玩令字 ≥20 句：10,360）；`poem_line_keywords` 65,295,126
  - 异常作品 365（原文为空 170、标题为空 15、标题为空且无法拆分 154、无法拆分 26）；`match_text` 非汉字/为空 0；诗句长度 min=1 / max=123 / avg=5.81
  - 质量报告：`backend/data/reports/import_report_20261219_052150.{json,md}`、`validation_report_20261218_154345.json`
- **MySQL 全量迁移**：迁移脚本完整迁移 14 张表、78,944,037 行（`poems` 1,012,503、`poem_lines` 11,376,746、`poem_sources` 1,242,361、`keywords` 16,756、`poem_line_keywords` 65,295,126），逐表校验一致并写入 `alembic_version=e5f6a7b8c9d0`，用时 3318.6 秒（约 55.3 分钟；本机 MySQL 8.4.9，迁移期间临时调大 buffer pool 加速，迁移结束服务恢复默认配置）；最终 MySQL 与 SQLite 数据逐项一致。
- **运行期联调**：后端连接最终 MySQL 数据执行 `tests/e2e_two_players.py` 全部通过（exit 0，含真实 30 秒超时、随机令字与人机对战，机器人自动应战成功）；Poetry-1 冒烟：在自定义令字「月」对局中提交新增作品陈高《新岁忆曾子白》诗句「经月愁闻雨，」判定有效（返回作品《新岁忆曾子白》/陈高），按标题检索到该作品；既有作品 id=2《帝京篇十首 二》验证同时保留 `chinese-poetry` 与 `Poetry-1` 来源记录；测试后清理测试用户并恢复业务基线（users=89、games=80、game_moves=128、mistakes=16、idempotency_records=180、rooms=0）。
- **自动化测试**：`pytest tests/ -q` → **154 passed**。

## 2. 数据管道验证

- 下载：稀疏检出 chinese-poetry @ `b8594f81a89752241442f2ce267d6f66f96704ee`，1,256 个数据文件原样保存（覆盖全唐诗、全宋诗、全宋词、唐诗三百首、宋词三百首、御定全唐詩、五代诗词、元曲、诗经、楚辞、曹操诗集、纳兰性德、水墨唐诗等诗、词、曲数据；不含蒙学/四书五经/论语/幽梦影等非诗、词、曲文集；manifest 记录 commit/URL/时间/大小）。
- 导入（`import_poetry.py` 全量诗、词、曲）：原始记录 389,087 → 入库作品 385,611（同数据集重复 596 条 + 与既有作品同文合并 2,880 条）、来源记录 389,077（chinese-poetry 389,067 + wikisource 10）、异常标记 363 部、失败 0。
- 规范化/拆句：全量规范化新增 295,611 条（清理非诗词作品前）；`split_poem_lines.py` 全量生成诗句 3,587,538 条（含诗句作品 385,263 部）；无法拆分 178 部（154 部标题为空残片 + 24 部有正文但无汉字诗句，ANOMALY 标记保留、不删除）。
- 令字索引：`build_keyword_index.py` 汉字 14,017 个，其中可玩令字（≥20 句）8,394 个，诗句↔汉字关联 20,507,075 条。
- **幂等重跑验证**：重复执行导入脚本时既有作品命中 `(title, author, content_hash)` 唯一键不重复入库（历史全量重跑 `inserted_poems=0` 已通过）；新增数据集解析失败数为 0。
- 质量检查（`validate_poetry.py`）：match_text 非汉字/为空 = 0；同文不同出处组 2,931；同题同作者多版本组 33,721；异常 363（原文为空 170、标题为空 15、标题为空且无法拆分 154、无法拆分 24）；诗句长度 min=1 / max=123 / avg=5.79，<2 字 4,399 条、>30 字 183 条。
- 来源核验：chinese-poetry 全部 389,067 条 `UNVERIFIED`；维基文库媒体 API 抽样 10 部 → VERIFIED 4 条 / DISPUTED 6 条（含 revid 与说明，见 DATA_QUALITY.md）。
- 导入报告（最终合并报告）：`backend/data/reports/import_report_20261219_052150.{json,md}`、`validation_report_20261218_154345.json`。
- Poetry-1 导入（`import_poetry1.py`）：853,389 行 → 损坏跳过 7、已有重复 226,388、内部重复 102、新增作品 626,892、来源 +853,284、失败 0（详见上文 Poetry-1 扩充与去重验证）。合并后最终题库 1,012,503 部作品、11,376,746 条诗句、65,295,126 条关联。

## 3. 联调验证（真实数据 + 真实服务）

### 3.1 双账号端到端脚本（`backend/tests/e2e_two_players.py`）

对运行中的后端（gevent + 真实 MySQL 8 数据；2026-12-17 在 MySQL 上重新验证通过）以两个独立账号执行完整流程，结果 **全部通过**：

1. 注册/登录两账号，Socket.IO 连接并收到 `state_sync`；
2. 创建自定义令字「月」房间 → 另一账号加入（`player_joined` 实时到达）→ 房主开局（`game_started`）；
3. 先手提交真实宋词《水调歌头》上下句「明月几时有，把酒问青天。」→ 判定有效（苏轼/水调歌头/2 句），双方实时收到 `poem_submitted / turn_changed / countdown_update`；同一 `request_id` 重放返回原结果；
4. 后手提交真实存在的无令字句「不知天上宫阙」→ `KEYWORD_MISSING` 判负、`poem_rejected + game_finished` 广播、错题本自动记录（令字/原始输入/关联诗句）、统计更新；
5. 随机令字房：系统抽到「紫」，按 `/api/poems/keyword/紫` 取真实诗句作答有效 → 后手放弃 → `RESIGNED` 结算与实时事件；
6. 超时房（timeout=30）：真实等待 30.5 秒，无任何客户端动作，由服务器 sweeper 触发 `game_timeout` 判负（当前玩家负、对手胜）；
7. 游戏记录/统计/诗词库：检索《水调歌头》与详情来源；《望嶽》详情含 chinese-poetry + wikisource 来源（revid=12919744，VERIFIED）；
7.5. 人机对战（API）：创建房间 → `add-bot` 自动邀请机器人「少陵野老」入座 → 开局 → 人类先手提交后，机器人经真实延时调度（1.5~4s）自动应战（提交真实诗句「空令五湖夜月，」王沂孙《青房并蒂莲》）→ 轮回人类 → 放弃结算；历史记录 opponent 含 `is_bot=true`；
8. 登出后旧 Token 立即 401。

### 3.2 浏览器端到端验证（无头 Edge + CDP，`backend/tests/ui_e2e_edge.py`）

对 Vite 开发服务器 + 真实后端执行真实页面交互，结果 **全部通过，且无未捕获 JS 错误**；共 18 张截图为证（`backend/data/screenshots/`）：

| 步骤 | 验证内容 | 截图 |
|---|---|---|
| 1 | 注册页表单注册 → 自动登录 → 首页欢迎信息 | 01_register, 02_home |
| 2 | 游戏大厅列表渲染 | 03_lobby |
| 3 | 创建房间页（自定义令字 月）→ 进入等待页 | 04_create_room |
| 4 | 脚本玩家（API）加入 → 等待页经 Socket 实时变为 2/2 | 05_waiting_room |
| 5 | 点击开始游戏 → 对战页（令字/倒计时/双方）；脚本玩家先手提交真实诗句，浏览器实时出现（作者/作品/朝代） | 06_battle_started, 07_battle_after_remote_move |
| 6 | 浏览器输入并提交「不知天上宫阙」→ 判负 → 自动跳转结果页（负/不含令字/完整记录） | 08_result_lose |
| 7 | 错题本列表与详情抽屉（关联《水调歌头》苏轼） | 09_mistakes, 10_mistake_detail |
| 8 | 游戏记录列表、个人中心统计 | 11_history, 12_profile |
| 9 | 第二局点击「放弃本局」→ 校验任务书指定确认文案 → 确定放弃 → 结果页（主动放弃） | 13_resign_confirm, 14_result_resigned |
| 10 | 诗词库：按题名+作者检索、作品全文/拆分诗句/来源与核验表格、令字查句 Tab | 15_poem_search, 16_poem_detail, 17_keyword_lines |
| 11 | 顶栏退出登录 → 回到登录页且本地 Token 清除 | 18_login_after_logout |

### 3.3 新功能验证（第二轮迭代，`backend/tests/ui_e2e_new_features.py` + API 断言）

结果 **全部通过，且无未捕获 JS 错误**（截图 `n01`~`n18` 在 `backend/data/screenshots/`）：

| 项目 | 验证内容 | 结果 |
|---|---|---|
| 开始游戏无反应修复 | 复现根因：同浏览器第二个标签页注册账号覆盖了共享 localStorage Token → 第一个标签页点击开始游戏以错误身份请求 `POST /start` 得 403（服务端日志实证：room 11 房主=野牛、请求身份=大野牛）。修复：登录态改用**标签页级 sessionStorage**；开始按钮在人数不足时给出 warning 提示；403/409 错误自动提示并刷新身份与房间。复测：两个标签页分别注册 A/B 账号（Token 互不覆盖、B 注册后 A 页登录态不变）→ A 建房 → B 加入 → A 点「开始游戏」正常进入对战页；对局结束经 Socket 实时推送自动跳转结果页 | ✅ n01、n02 |
| 大厅仅展示单人等待房间 & 结束/解散房间不落库 | ① 单人房间点击开始游戏出现「需要两名玩家才能开始游戏」提示；② 离开房间确认文案含「房间将自动解散」→ 离开后房间立即删除（GET 404/2001）、成员 0、大厅接口与页面均不再展示该房间且列表所有项均为 1 人 WAITING；③ 房主离开→房主自动移交给另一位玩家（WAITING 保留，此时大厅可见）；④ 最后一名玩家离开→房间删除（404/2001，大厅不展示）；⑤ 对局结束（放弃/判负/超时）→ 结算事务内删除房间与成员记录，历史仍显示 room_name 快照（后端测试 + 真实 Socket 断开测试 + 真实数据库核对：0 残留房间/0 孤立成员，33 局历史均有 room_name 快照） | ✅ n09 |
| 人机对战（含自定义令字机器人应战） | 主页显示「人机对战」入口 → 点击进入与创建房间相同页面（`?mode=bot`，标题/文案切换）→ 填房间名/自定义令字「花」并点「创建并邀请机器人」→ 等待页实时出现机器人「蒲江词客」座位（带「机器人」标识，2/2，提示点击开始游戏）→ 用户点击「开始游戏」进入对战页（令字「花」、机器人标识）→ 人类提交「花鳥自參差。」→ 机器人自动应战「鶯花御苑看將盡，」→ 第 2 轮人类提交「花銷蔥嶺雪，」后机器人再应战「兼花鎖斷魂。」→ 放弃结算，结果页/历史页均显示机器人对手标识 | ✅ n03~n08 |
| 机器人稳健性加固（自定义令字场景） | 选句排除超出 MAX_SUBMIT_HANZI/MAX_SUBMIT_RAW_CHARS 的候选、优先避开 □ ［ [ （ ( 【 等念白/校勘标记行；提交遇 VALIDATION_ERROR 自动换句重试（≤3 次）；候选耗尽或重试失败主动认输（RESIGNED）避免沉默至超时；机器人选句/结算前先释放事务再进入业务锁 | ✅ 后端 test_bot 新增 3 用例 + e2e 人机局 + 浏览器人机局 |
| 自定义令字合法性校验（前端+后端） | 创建房间页选择「自定义令字」输入不在合法令字库的单字「龘」→ 点击创建被表单校验拦截，提示「龘」不在合法令字库中，请重新输入，停留在创建页（无请求成功）；绕过前端直接 POST /api/rooms → 400 / 2007 且 message 含「不在合法令字库中，请重新输入」；合法令字（如「花」）正常创建；等待页修改设置弹窗同样异步校验 | ✅ n10 + 后端 test_rooms 断言 |
| start.bat 启停 | 运行根目录 `start.bat`：启动器同窗口拉起后端（:5000）与前端（:5173），等待就绪并打印地址；仅终止启动器进程（模拟关闭控制台窗口）后，Job Object 自动终止全部子进程（run.py / vite），5000/5173 端口释放、无残留进程；重复运行时有端口占用检查与依赖检查提示 | ✅ 进程级验证 |
| 添加诗词到题库 & 我的诗词管理 | 主页「添加诗词」入口（`a.entry-card`）→ `/poems/mine` 表单（标题/作者/朝代/文体/来源/正文，实时拆分预览）→ 填写并添加 → 列表显示新作品（`n11`）→ 诗词库按标题检索出现并带「我的投稿」标记（`n12`）→ 创建自定义令字「月」人机房间，浏览器在对战页提交新增诗句「月映新亭投稿句」→ 判定有效、归属新作品《新亭投稿…》，机器人自动应战（`n13`）→ 返回我的诗词点击「修改」改名保存成功（`n14`）→ 点击「删除」二次确认后从列表与诗词库移除、接口返回 404/5001（`n15`） | ✅ n11~n15 + 后端 test_poem_management 6 项 |
| 前端 UI 优化（UI/UX Pro Max） | 安装评分最高的 UI/UX Pro Max 技能并按其建议对全部 13 个页面统一优化：宣纸 E-Ink 主题 token、SVG 图标（移除 emoji 图标）、双栏登录/注册页、粘性墨色导航、首页卡片与入口重设计、表单/表格/空状态/加载反馈/按钮状态、倒计时圆环与对战诗句流、二次确认与 Toast；补充全局 `:focus-visible` 焦点环、`prefers-reduced-motion` 降级与移动端响应式断点；`npm run build` 通过，`ui_e2e_edge.py` 全流程 18 张截图与 `ui_e2e_new_features.py` 全部通过且无未捕获 JS 错误 | ✅ 18 + 18 张截图 |
| 提示文案优化 | 逐页精简提示/副标题/空状态/确认框/Toast 文案，去除重复与冗余引导（超时说明、侧栏推广、重复状态描述等），修正语病并统一用词（如「已保存」「已添加」「暂无投稿」「加载失败」）；接口校验失败仍保留表单输入；浏览器全流程验证通过 | ✅ 文案审查 + UI 回归 |
| 主页布局与入口去重 | 移除 Hero 区「与人机对战」「进入大厅」两个重复按钮；导航栏精简为页面入口（游戏大厅 / 诗词库 / 错题本 / 游戏记录），个人中心仅通过右上角用户头像与昵称进入；主页卡片只保留 3 个动作入口并仅显示卡片名称（人机对战 / 创建房间 / 添加诗词），卡片改为三列横向布局（`n00`）；替换为古风飞花令徽标（红底金边梅花印章 + 金色流风纹，官网 favicon 同步）；浏览器断言导航/卡片无重复目标、卡片无描述与引导文案、头像昵称链接与 logo 加载正常 | ✅ n00 + 布局断言 |
| 错题本清空 | 错题本页右上角「清空错题本」→ 二次确认 → `DELETE /api/mistakes` → 清空本人全部错题并显示「已清空 N 条错题」，页面为空态（`n16`）；后端测试验证返回条数、幂等与用户隔离 | ✅ n16 + test_mistakes 新增用例 |
| 自定义头像 | 个人中心上传 48×48 PNG 测试头像 → 顶部提示「头像已更新」，个人中心大头像与导航栏头像同步显示自定义图片（`n17`），公开头像地址可直接访问；点击「恢复默认头像」→ 恢复按用户名自动生成的首字头像（导航栏/个人中心同步），接口 `avatar_url=null`，旧头像地址 404（`n18`）；后端 test_avatar 3 项 + 浏览器验证均通过 | ✅ n17、n18 + test_avatar |

## 4. 验收标准对照（任务书第十九节）

| # | 验收项 | 结果 | 依据 |
|---|---|---|---|
| 1 | 注册、登录、退出 | ✅ | test_auth / UI 步骤 1、11 |
| 2 | 创建带自定义名称房间 | ✅ | test_rooms / UI 步骤 3 |
| 3 | 设置 30~120 秒超时 | ✅ | test_create_room_timeout_bounds（含 29/121 拒绝） |
| 4 | 两名玩家加入同一房间 | ✅ | test_rooms / e2e / UI 步骤 4 |
| 5 | 房主开始游戏 | ✅ | test_rooms / UI 步骤 5 |
| 6 | 随机令字与随机先手 | ✅ | test_start_random_keyword_and_timeout / e2e 对局二 |
| 7 | 自由提交真实古诗词句 | ✅ | test_game_rules / e2e（水调歌头、动态令字诗句） |
| 8 | 不要求上下句/固定答案接诗 | ✅ | 匹配算法为库内精确匹配，无答案表（ARCHITECTURE §4） |
| 9 | 准确判断诗句是否存在 | ✅ | test_match_*（含错字/繁简/跨作品/句中截取不通过） |
| 10 | 判断是否包含令字 | ✅ | test_missing_keyword_loses_game |
| 11 | 判断本局是否重复 | ✅ | test_duplicate_*（含标点差异与拆段复用） |
| 12 | 有效提交后切换行动玩家 | ✅ | test_valid_single_line_submit |
| 13 | 每回合重新倒计时 | ✅ | test_deadline_reset_each_turn_not_carryover |
| 14 | 超时立即判负 | ✅ | test_timeout_*（30s/120s、真实 30.5s e2e） |
| 15 | 主动放弃立即判负 | ✅ | test_resign_* / UI 步骤 9 |
| 16 | 超时/放弃/提交并发不重复结算 | ✅ | test_concurrency 9 项 |
| 17 | 错误提交自动进错题本 | ✅ | test_mistakes / UI 步骤 7 |
| 18 | 只能访问自己的个人数据 | ✅ | test_mistakes_isolated_between_users、非参与者 403/404 |
| 19 | WebSocket 实时同步 | ✅ | test_sockets 9 项 / e2e / UI 步骤 4、5 |
| 20 | 结束后查看完整对战记录 | ✅ | test_game_detail_and_history / 结果页 |
| 21 | 诗词库可追溯来源 | ✅ | poem_sources 全字段 + 详情接口/页面 + wikisource 抽样 |
| 22 | 数据采集可重复执行且避免重复导入 | ✅ | 幂等重跑验证（inserted 0 / existing 91559）+ 全量诗/词/曲导入 1,256 文件/389,087 记录失败 0 + Poetry-1 去重导入（合并既有重复 226,388/内部重复 102，新增 626,892） |
| 23 | 通过自动化测试 | ✅ | 154 passed + MySQL 迁移/E2E 验证 + e2e + 浏览器验证（3 个脚本） |
| 24 | 可在 Linux 部署 | ✅ | deploy/ 模板与迁移脚本 + docs/DEPLOYMENT.md（本机以开发模式 + MySQL 验证） |

## 5. 已知限制与说明

- `PLAYER_DISCONNECTED` 仅保留枚举值，断线判负规则未启用（按任务书"仅在明确启用后使用"）；断线由回合超时兜底，重连自动同步快照。
- 部署形态为单进程（gunicorn gevent workers=1，因 `user_sids`、分段锁、sweeper 为进程内状态）；数据库已迁移至 MySQL 8，多进程演进（Redis message_queue / 共享状态）路径见 ARCHITECTURE.md §9、DATABASE.md §3。
- 诗词数据按来源原样入库：`全唐诗`/`唐诗三百首`/`全宋诗`/`御定全唐詩` 为繁体字、`宋词`/`元曲` 等为简体字，不做繁简转换（例如全唐诗《静夜思》为"牀前看月光…舉頭望山月"版本），匹配须与库中原文完全一致。
- 题库范围限定为诗、词、曲（含诗经、楚辞）：蒙学（三字经/千字文/弟子规/古文观止等）、四书五经、论语、幽梦影等非诗、词、曲文集已从题库中排除。
- 前端依赖 `axios@1.7.9`：本机 npm 安全防火墙（OpenSSF 恶意包库）拦截了最新版 axios，已固定使用稳定的 1.7.9（功能满足需求）。
- 随机令字在可玩令字（≥20 句）中均匀抽取，可能抽到高频虚字（如"不"）或较冷门字，属规则容许范围。
- 浏览器验证使用无头 Edge + CDP 驱动（环境未连接 Chrome 扩展），真实页面交互与截图见 `backend/data/screenshots/`。
- 登录态保存在标签页会话（sessionStorage）：同一浏览器不同标签页可分别登录不同账号；关闭标签页后需重新登录（换取多标签页互不覆盖的隔离性）。
- 自定义头像文件保存在本地磁盘 `backend/data/avatars/`（单进程/单机部署适用；多实例部署可改为对象存储并统一 `avatar_url` 前缀）。
- 机器人对局计入个人统计与历史记录；机器人无句可答时会主动认输（RESIGNED），极端情况下人类可能因此获胜。
- 机器人不享受任何规则特权：选句会排除超出提交长度上限或带念白/校勘标记的候选；极端情况下若仍被校验拒绝会换句重试，重试耗尽则认输。
- 数据库并发控制：运行期 MySQL InnoDB 事务 + 进程内分段锁 + 条件 UPDATE（CAS）+ 唯一约束/幂等表；等待对局/房间分段锁前先结束当前会话，避免持事务等待锁。SQLite 兼容层（按需写事务 `BEGIN IMMEDIATE`）保留用于自动化测试与临时切换；已用并发测试连续多轮重复运行验证稳定（详见 ARCHITECTURE.md §7）。
- 离线数据采集/清洗脚本仍以 SQLite 作为暂存库，完成后通过 `deploy/migrate_sqlite_to_mysql.py` 迁入 MySQL（见 DEPLOYMENT.md §4.4）。
