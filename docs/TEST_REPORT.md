# 测试报告（TEST_REPORT）

- 报告日期：2026-12-16
- 测试环境：Windows 11 Pro for Workstations；Python 3.12.8；Node v26.15.0 / npm 11.21.3；
  Flask 3.1.3 / Flask-SQLAlchemy 3.1.1 / SQLAlchemy 2.1.10 / Flask-SocketIO 5.7.3 / gevent 26.9.0；
  Vue 3.5 / Vite 8.4.4 / Element Plus 2.14 / Pinia 4.1 / Vue Router 5.7 / axios 1.7.9 / socket.io-client 4.8；
  测试数据库：每测试独立临时 SQLite 文件；真实数据联调：`backend/data/feihualing.db`（91,002 部作品）。

## 1. 自动化测试（pytest）

命令：`cd backend && .venv/Scripts/python.exe -m pytest tests/ -q`

**结果：137 passed, 0 failed（约 45 秒）**

| 测试文件 | 用例数 | 覆盖内容 |
|---|---|---|
| test_auth.py | 10 | 注册（成功/重复用户名/各类校验）、登录（成功/错密码/不存在）、Token 缺失/无效/过期/吊销、登出、改密（原密码错误/规则/旧 Token 失效/新旧密码登录） |
| test_text_norm.py | 9 | 输入规范化（空白/全半角/标点差异、不改汉字、繁简不转换）、拆句、纯标点过滤 |
| test_poems_api.py | 15 | 诗词搜索（题名/作者/朝代/内容/令字/分页/LIKE 转义）、令字列表与可玩标识、按令字查句、作品详情与来源、**精确匹配算法**（单句/上下句/标点空白变体/三句/不连续/跨作品/句中截取/错字/繁简/最短句段与 poem_id 平局规则） |
| test_rooms.py | 18 | 建房（名称/超时 30~120/自定义令字含「不在合法令字库中」校验）、加入（成功/满员/重复幂等/不存在/已开局/已结束或已解散房间 404）、开局（房主/人数/随机令字/双开局幂等）、修改配置（房主/开局后拒绝）、离开（普通/房主解散并删除房间/对局中拒绝/重复离开 404）、房间列表（仅 1 人 WAITING、已满/进行中/已删除不展示、无 status 筛选、分页/can_join）、**对局结束保留 room_name 快照且房间与成员记录删除** |
| test_game_rules.py | 18 | 对局初始载荷、有效单句与上下句提交（作者/题目/展示文本）、标点空白差异、三句连续、每回合倒计时完整重置、POEM_NOT_FOUND / KEYWORD_MISSING / DUPLICATE 三类判负与错题字段、标点差异判重、拆段复用判重、跨局可用同句、错字/繁体不模糊匹配、非当前玩家/已结束/非参与者无副作用、空输入与超长输入不判负、缺 request_id、对局详情与历史（my_result） |
| test_timeout.py | 11 | 30s/120s 超时、恰好截止时刻仍有效、sweeper 立即判负且不重复结算、**超时后提交被拒绝（先结算 TIMEOUT、不记错题不写行动）**、非当前玩家迟到请求触发超时、定时器延迟时读取详情/历史同样惰性结算、超时后放弃不覆盖、关闭浏览器照样超时、成功作答后下一玩家超时判负、game_timeout/game_finished 事件次数 |
| test_resign.py | 8 | 当前玩家放弃结算（winner/loser/finished_at/duration）、非当前玩家/已结束/不存在/非参与者拒绝、同 request_id 重放、双点击不同 request_id 幂等、放弃后提交拒绝、**放弃与超时同刻（超时优先，不产生 RESIGNED）**、缺少 request_id |
| test_mistakes.py | 9 | 三类错误自动记录与字段校验、筛选（令字/错误类型/组合/非法参数）、详情含关联诗句、用户隔离（列表/详情/删除越权均 404 4001）、分页（时间倒序）、删除、**重试幂等（错题/行动/幂等记录/结束广播均只一次）**、有效提交重放返回原结果（对手已落子亦不改变）、不同请求同内容生成多条错题、超时/放弃不记错题 |
| test_users_stats.py | 4 | 个人资料、初始统计、混合对局后胜/负/胜率/有效提交/错题数、进行中对局不计入统计、未登录 401 |
| test_sockets.py | 9 | 无效/吊销 Token 拒绝连接、连接即推 state_sync、房间/对局事件全链路（game_started → poem_submitted/turn_changed/countdown_update → poem_rejected/game_finished）、resign/timeout 事件广播、join_room 权限（非成员 action_error）与快照、leave_room 停止推送、**重连收到进行中对局快照与倒计时**、同一用户多连接均能收到事件 |
| test_room_lifecycle.py | 4 | 房主离开→房主自动移交（新房主获得房主权限、前房主失权）；访客离开后房主离开→房间自动解散并删除（DB 无房间/成员行，GET 404/2001）；断线宽限清理尊重在线连接（有连接不清理/无连接移出/房主断线解散删除/重复调用 False）；真实 Socket 断开→宽限期后自动离开→双方都断开→房间记录删除 |
| test_bot.py | 13 | 邀请机器人入座（随机风雅昵称/机器人标识/幂等不重复）；权限与状态（非房主 403、不存在 404、满员 2002、已开局 2003、未登录 401）；昵称唯一且来自名号池；人类先手→提交→机器人自动选句有效作答→轮回人类；机器人先手自动落子；非机器人回合/已结束不动作；多轮无重复应战→候选耗尽后主动认输(RESIGNED)；调度钩子仅在机器人回合触发；**真实计时器自动落子**（人类提交后与机器人先手开局两条调度路径）；**选句避免 □ 等念白/校勘标记行并排除超长候选（MAX_SUBMIT_HANZI/MAX_SUBMIT_RAW_CHARS）**；**候选全部超限时主动认输**；**校验失败（超长文本）自动排除并换句重试（最多 3 次）** |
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

> 并发正确性的根基：事务内条件 UPDATE（CAS）+ 按需写事务（读语句自动提交不占锁，首条写语句前 `BEGIN IMMEDIATE`）+ 进程内分段可重入锁 + 幂等记录表，
> 详见 docs/ARCHITECTURE.md §7。

## 2. 数据管道验证

- 下载：稀疏检出 chinese-poetry @ `b8594f81a89752241442f2ce267d6f66f96704ee`，99 个数据文件原样保存（manifest 记录 commit/URL/时间）。
- 导入（`import_poetry.py` 首次）：原始记录 91,559 → 入库作品 91,002（重复合并 557）、来源记录 91,546、异常标记 315、失败 0。
- 规范化/拆句：`normalize_poems.py` 90,855 条；`split_poem_lines.py` 生成诗句 974,405 条；无法拆分 176 部（ANOMALY 标记，不删除）。
- 令字索引：`build_keyword_index.py` 汉字 11,693 个，其中可玩令字（≥20 句）6,191 个，诗句↔汉字关联 5,314,770 条。
- **幂等重跑验证**：再次执行 `import_poetry.py` → `inserted_poems=0, existing_poems=91559, duplicate_records=0, failures=0`，无重复数据与来源记录。
- 质量检查（`validate_poetry.py`）：match_text 非汉字/为空 = 0；同文不同出处组 760；同题同作者多版本组 4,795；异常 337（原文为空 147、标题为空 14、标题为空且无法拆分 154、无法拆分 22）。
- 来源核验：chinese-poetry 全部 91,546 条 `UNVERIFIED`；维基文库媒体 API 抽样 10 部 → VERIFIED 4 条 / DISPUTED 6 条（含 revid 与说明，见 DATA_QUALITY.md）。
- 导入报告：`backend/data/reports/import_report_20261216_062129.{json,md}`、`validation_report_20261216_061753.json`。

## 3. 联调验证（真实数据 + 真实服务）

### 3.1 双账号端到端脚本（`backend/tests/e2e_two_players.py`）

对运行中的后端（gevent + 真实 SQLite）以两个独立账号执行完整流程，结果 **全部通过**：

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

结果 **全部通过，且无未捕获 JS 错误**（截图 `n01`~`n10` 在 `backend/data/screenshots/`）：

| 项目 | 验证内容 | 结果 |
|---|---|---|
| 开始游戏无反应修复 | 复现根因：同浏览器第二个标签页注册账号覆盖了共享 localStorage Token → 第一个标签页点击开始游戏以错误身份请求 `POST /start` 得 403（服务端日志实证：room 11 房主=野牛、请求身份=大野牛）。修复：登录态改用**标签页级 sessionStorage**；开始按钮在人数不足时给出 warning 提示；403/409 错误自动提示并刷新身份与房间。复测：两个标签页分别注册 A/B 账号（Token 互不覆盖、B 注册后 A 页登录态不变）→ A 建房 → B 加入 → A 点「开始游戏」正常进入对战页；对局结束经 Socket 实时推送自动跳转结果页 | ✅ n01、n02 |
| 大厅仅展示单人等待房间 & 结束/解散房间不落库 | ① 单人房间点击开始游戏出现「需要两名玩家才能开始游戏」提示；② 离开房间确认文案含「房间将自动解散」→ 离开后房间立即删除（GET 404/2001）、成员 0、大厅接口与页面均不再展示该房间且列表所有项均为 1 人 WAITING；③ 房主离开→房主自动移交给另一位玩家（WAITING 保留，此时大厅可见）；④ 最后一名玩家离开→房间删除（404/2001，大厅不展示）；⑤ 对局结束（放弃/判负/超时）→ 结算事务内删除房间与成员记录，历史仍显示 room_name 快照（后端测试 + 真实 Socket 断开测试 + 真实数据库核对：0 残留房间/0 孤立成员，33 局历史均有 room_name 快照） | ✅ n09 |
| 人机对战（含自定义令字机器人应战） | 主页显示「人机对战」入口 → 点击进入与创建房间相同页面（`?mode=bot`，标题/文案切换）→ 填房间名/自定义令字「花」并点「创建并邀请机器人」→ 等待页实时出现机器人「蒲江词客」座位（带「机器人」标识，2/2，提示点击开始游戏）→ 用户点击「开始游戏」进入对战页（令字「花」、机器人标识）→ 人类提交「花鳥自參差。」→ 机器人自动应战「鶯花御苑看將盡，」→ 第 2 轮人类提交「花銷蔥嶺雪，」后机器人再应战「兼花鎖斷魂。」→ 放弃结算，结果页/历史页均显示机器人对手标识 | ✅ n03~n08 |
| 机器人稳健性加固（自定义令字场景） | 选句排除超出 MAX_SUBMIT_HANZI/MAX_SUBMIT_RAW_CHARS 的候选、优先避开 □ ［ [ （ ( 【 等念白/校勘标记行；提交遇 VALIDATION_ERROR 自动换句重试（≤3 次）；候选耗尽或重试失败主动认输（RESIGNED）避免沉默至超时；机器人选句/结算前先释放事务再进入业务锁 | ✅ 后端 test_bot 新增 3 用例 + e2e 人机局 + 浏览器人机局 |
| 自定义令字合法性校验（前端+后端） | 创建房间页选择「自定义令字」输入不在合法令字库的单字「龘」→ 点击创建被表单校验拦截，提示「龘」不在合法令字库中，请重新输入，停留在创建页（无请求成功）；绕过前端直接 POST /api/rooms → 400 / 2007 且 message 含「不在合法令字库中，请重新输入」；合法令字（如「花」）正常创建；等待页修改设置弹窗同样异步校验 | ✅ n10 + 后端 test_rooms 断言 |
| start.bat 启停 | 运行根目录 `start.bat`：启动器同窗口拉起后端（:5000）与前端（:5173），等待就绪并打印地址；仅终止启动器进程（模拟关闭控制台窗口）后，Job Object 自动终止全部子进程（run.py / vite），5000/5173 端口释放、无残留进程；重复运行时有端口占用检查与依赖检查提示 | ✅ 进程级验证 |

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
| 22 | 数据采集可重复执行且避免重复导入 | ✅ | 幂等重跑验证（inserted 0 / existing 91559） |
| 23 | 通过自动化测试 | ✅ | 137 passed + e2e + 浏览器验证（3 个脚本） |
| 24 | 可在 Linux 部署 | ✅ | deploy/ 模板 + docs/DEPLOYMENT.md（本机以开发模式验证） |

## 5. 已知限制与说明

- `PLAYER_DISCONNECTED` 仅保留枚举值，断线判负规则未启用（按任务书"仅在明确启用后使用"）；断线由回合超时兜底，重连自动同步快照。
- 部署形态为单进程（gunicorn gevent workers=1）；多进程/MySQL 演进路径见 ARCHITECTURE.md §9、DATABASE.md §3。
- 诗词数据按来源原样入库：`全唐诗`/`唐诗三百首` 为繁体字、`宋词` 等为简体字，不做繁简转换（例如全唐诗《静夜思》为"牀前看月光…舉頭望山月"版本），匹配须与库中原文完全一致。
- 前端依赖 `axios@1.7.9`：本机 npm 安全防火墙（OpenSSF 恶意包库）拦截了最新版 axios，已固定使用稳定的 1.7.9（功能满足需求）。
- 随机令字在可玩令字（≥20 句）中均匀抽取，可能抽到高频虚字（如"不"）或较冷门字，属规则容许范围。
- 浏览器验证使用无头 Edge + CDP 驱动（环境未连接 Chrome 扩展），真实页面交互与截图见 `backend/data/screenshots/`。
- 登录态保存在标签页会话（sessionStorage）：同一浏览器不同标签页可分别登录不同账号；关闭标签页后需重新登录（换取多标签页互不覆盖的隔离性）。
- 机器人对局计入个人统计与历史记录；机器人无句可答时会主动认输（RESIGNED），极端情况下人类可能因此获胜。
- 机器人不享受任何规则特权：选句会排除超出提交长度上限或带念白/校勘标记的候选；极端情况下若仍被校验拒绝会换句重试，重试耗尽则认输。
- SQLite 事务采用按需写事务策略：读语句自动提交不持锁，事务内首条写语句前执行 `BEGIN IMMEDIATE`；等待对局/房间分段锁前先结束当前会话，避免持事务等待锁。已用并发测试连续多轮重复运行验证稳定（详见 ARCHITECTURE.md §7）。
