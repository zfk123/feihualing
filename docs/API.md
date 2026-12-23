# API 设计（API）

所有 REST 接口前后端分离，请求/响应均为 JSON（UTF-8）。除注册/登录外均需请求头 `Authorization: Bearer <JWT>`。
时间序列化：ISO8601 UTC（`YYYY-MM-DDTHH:MM:SS.mmmZ`）；对局相关载荷同时给出 `*_ms`（UTC epoch 毫秒）。

## 1. 统一响应

```json
{ "code": 0, "message": "success", "data": {} }
```

- 成功 `code=0`，HTTP 200。
- 业务错误 `code` 非 0，HTTP 状态与错误类别一致，`message` 为可读中文原因，`data` 可含附加信息。
- 分页列表 `data` 统一为：`{ "items": [...], "total": 123, "page": 1, "page_size": 10 }`。

## 2. 错误码表（app/errors/codes.py）

| code | 名称 | HTTP | 说明 |
|---|---|---|---|
| 0 | SUCCESS | 200 | 成功 |
| 1000 | VALIDATION_ERROR | 400 | 参数校验失败（含空输入、超长、非法格式） |
| 1001 | UNAUTHORIZED | 401 | 未登录 / Token 无效、过期、已吊销 |
| 1002 | FORBIDDEN | 403 | 无权限 |
| 1003 | NOT_FOUND | 404 | 资源不存在 |
| 1004 | CONFLICT | 409 | 状态冲突 |
| 1005 | INTERNAL_ERROR | 500 | 服务器内部错误 |
| 1101 | USERNAME_TAKEN | 409 | 用户名已存在 |
| 1102 | INVALID_CREDENTIALS | 401 | 用户名或密码错误 |
| 1103 | ACCOUNT_DISABLED | 403 | 账号已停用 |
| 1104 | OLD_PASSWORD_INCORRECT | 400 | 原密码不正确 |
| 2001 | ROOM_NOT_FOUND | 404 | 房间不存在 |
| 2002 | ROOM_FULL | 409 | 房间人数已满 |
| 2003 | ROOM_NOT_WAITING | 409 | 房间不在等待状态（如已开局；房间解散删除后返回 2001） |
| 2004 | NOT_ROOM_HOST | 403 | 非房主操作 |
| 2005 | NOT_IN_ROOM | 403 | 不在该房间中 |
| 2006 | CANNOT_LEAVE_PLAYING | 409 | 对局进行中不可离开房间（可放弃） |
| 2007 | INVALID_KEYWORD | 400 | 自定义令字不合法（须为令字库可玩单字） |
| 2008 | NOT_ENOUGH_PLAYERS | 409 | 开局需要恰好 2 名玩家 |
| 3001 | GAME_NOT_FOUND | 404 | 对局不存在 |
| 3002 | NOT_GAME_PARTICIPANT | 403 | 非本局参与者 |
| 3003 | GAME_NOT_PLAYING | 409 | 对局已结束 |
| 3004 | NOT_YOUR_TURN | 409 | 不是当前行动玩家 |
| 4001 | MISTAKE_NOT_FOUND | 404 | 错题不存在（或非本人） |
| 5001 | POEM_NOT_FOUND | 404 | 作品不存在 |
| 5002 | KEYWORD_NOT_FOUND | 404 | 令字/字符不在索引中 |
| 5003 | POEM_DUPLICATE | 409 | 诗词库中已存在相同作品（标题、作者、正文一致） |
| 5004 | POEM_NOT_OWNED | 403 | 只能管理自己添加的诗词 |

## 3. 认证 API

### POST /api/auth/register
请求：`{ "username": "飞花玩家", "password": "abc12345", "confirm_password": "abc12345" }`
- 用户名：去首尾空格后 2~30 字符，仅中文/英文/数字/下划线，唯一；密码：8~64 位且含字母和数字；两次一致。
响应 `data`：`{ "user": { "id": 1, "username": "飞花玩家", "avatar_url": null, "created_at": "...", "updated_at": "..." } }`
错误：1000 / 1101。

### POST /api/auth/login
请求：`{ "username": "...", "password": "..." }`
响应 `data`：`{ "token": "<JWT>", "user": { "id": 1, "username": "...", "avatar_url": null } }`
错误：1000 / 1102 / 1103。

### POST /api/auth/logout（需登录）
吊销当前 Token（jti 入 revoked_tokens）。响应 `data: null`。

### GET /api/auth/me（需登录）
响应 `data`：`{ "id": 1, "username": "...", "avatar_url": "/api/users/avatars/..." | null, "created_at": "...", "updated_at": "..." }`

### POST /api/auth/change-password（需登录）
请求：`{ "old_password": "...", "new_password": "...", "confirm_password": "..." }`
校验旧密码与新密码规则；成功后 `token_version+1`（所有旧 Token 失效，需重新登录）。响应 `data: null`。
错误：1000 / 1104。

## 4. 房间 API

房间对象（Detail）：
```json
{
  "id": 1, "room_name": "明月几时有", "status": "WAITING",
  "host": { "id": 1, "username": "userA", "avatar_url": null, "is_bot": false },
  "keyword_mode": "RANDOM", "custom_keyword": null,
  "bot_difficulty": null,
  "timeout_seconds": 60,
  "players": [{ "id": 1, "username": "userA", "avatar_url": null, "is_host": true, "is_bot": false }],
  "player_count": 1, "max_players": 2,
  "created_at": "...", "updated_at": "..."
}
```

### POST /api/rooms
请求：`{ "room_name": "明月几时有", "keyword_mode": "RANDOM", "custom_keyword": null, "timeout_seconds": 60 }`
- `room_name`：去首尾空格 2~30 字符，仅中文/英文/数字。
- `keyword_mode`：`RANDOM` | `CUSTOM`；CUSTOM 时 `custom_keyword` 必填且为令字库可玩单字。
- `timeout_seconds`：整数 30~120，默认 60。
创建后房主自动成为第一个玩家。响应 `data`：房间对象。
错误：1000 / 2007。

### GET /api/rooms?page=1&page_size=10
游戏大厅列表：**仅展示仍有一席空位的等待房间**（`status=WAITING` 且恰好 1 名玩家），按创建时间倒序（同时间按 id 倒序）。
不再支持 `status` 筛选参数（传入将被忽略）；已满 2 人、对局进行中、已结束/已解散的房间均不展示（后两者记录已删除）。列表项：
```json
{
  "id": 1, "room_name": "明月几时有",
  "host": { "id": 1, "username": "userA", "avatar_url": null },
  "player_count": 1, "max_players": 2, "status": "WAITING",
  "keyword_mode": "RANDOM", "timeout_seconds": 60,
  "can_join": true, "created_at": "..."
}
```
`can_join`：当前用户可加入（本人未在该房间中；本人所在的单人等待房间展示为 `false`，前端显示「进入」）。

### GET /api/rooms/{room_id}
响应 `data`：房间对象（含 custom_keyword、players）。对局结束后房间保留为 `WAITING` 状态供「再来一局」复用（机器人成员在结算时离座）；所有真人玩家离开或房间解散后才被删除，此时返回 404 错误码 2001。房间号按当前最小空闲正整数分配，已释放的房间号会被后续创建复用。

### POST /api/rooms/{room_id}/join
- 已是成员 → 幂等成功返回房间对象。
- 对局进行中（PLAYING）→ 2003；已满 → 2002；房间不存在或已解散删除 → 2001。
成功后广播 `player_joined`。响应 `data`：房间对象。

### POST /api/rooms/{room_id}/leave
- WAITING：移除自己；若离开者是房主且仍有其他玩家 → **房主自动移交给最早加入的玩家**（房间保持 WAITING）；
  若房间已无剩余玩家 → **房间自动解散（并在同一事务中删除房间与成员记录，不留存数据库）**。
- PLAYING → 2006 CANNOT_LEAVE_PLAYING（请使用 resign）。
- 房间不存在或已解散删除 → 2001 ROOM_NOT_FOUND。
成功后广播 `player_left`（`room` 为离开后的房间快照；解散时为删除前生成的 `status=CLOSED` 快照，客户端据此提示并返回大厅）。响应 `data: null`。
补充：等待房间的成员若全部 Socket 断线（如直接关闭页面）或离开等待页，宽限期（默认 15 秒，`DISCONNECT_ROOM_GRACE_SECONDS`）后按同一规则静默离开/移交/解散删除。

### POST /api/rooms/{room_id}/add-bot（邀请机器人 / 人机对战）
创建房间后不再提供独立人机入口，也不会自动邀请机器人；由房主在等待页手动调用本接口邀请机器人入座。
请求可选：`{ "difficulty": "EASY" | "NORMAL" | "HARD" }`，缺省 `NORMAL`；分别对应机器人每局最多成功作答 3 / 5 / 8 句，达到上限后轮到机器人时主动认输（RESIGNED，人类获胜）。
仅房主（2004）、仅 WAITING（2003）、未满员（2002）、房间不存在（2001）；难度非法返回 400/1000。
创建/复用一名机器人账号（`users.is_bot=1`，随机风雅昵称，如「青莲居士」「东坡居士」「易安居士」等，重名自动加数字后缀）并入座；房间对象返回 `bot_difficulty`。
房间已有机器人时幂等返回当前房间。成功后广播 `player_joined`（player 含 `is_bot: true`）。响应 `data`：房间对象（players 中机器人带 `is_bot: true`）。
开局后（POST /start）机器人由后端自动应战：轮到机器人行动时延时 1.5~4 秒提交一句包含令字、本局未使用过的真实诗句（经正常校验与 Socket 广播）。选句会排除超出提交长度上限（`MAX_SUBMIT_HANZI`/`MAX_SUBMIT_RAW_CHARS`）及带念白/校勘标记（□ ［ [ （ ( 【）的诗句并分层择优；若提交校验失败会自动换句重试（最多 3 次）；若该令字已无可用诗句，机器人主动放弃（RESIGNED）。对局结束时机器人成员自动离座，房间回到 WAITING；「再来一局」不会自动邀请机器人或自动开局，需房主在等待页手动邀请并点击开始。

### POST /api/rooms/{room_id}/update
仅房主（否则 2004）、仅 WAITING（否则 2003）。请求字段任意组合：
`{ "room_name": "...", "timeout_seconds": 60, "keyword_mode": "CUSTOM", "custom_keyword": "月", "bot_difficulty": "EASY" }`（`bot_difficulty` 可在机器人已入座时修改为 EASY/NORMAL/HARD）
切换为 CUSTOM 时必须有合法 custom_keyword（须为令字库中 `is_playable=1` 的单字，否则 2007，提示「不在合法令字库中，请重新输入」）；切回 RANDOM 清空 custom_keyword。成功后广播 `room_updated`。响应 `data`：房间对象。

### POST /api/rooms/{room_id}/start
仅房主（2004），房间 WAITING 且恰好 2 人（2008）。若房间已 PLAYING 且请求者为房主 → 幂等返回当前对局。
开局：随机可玩令字（RANDOM）或校验 custom_keyword（不在合法令字库返回 2007）；随机先手；`turn_deadline = now + timeout_seconds`；同时把房间名称写入 `games.room_name` 作为快照，并在人机对局时把房间的 `bot_difficulty` 写入 `games.bot_difficulty` 快照（真人局为 null）。房间 STATUS → PLAYING。对局结束时移除机器人成员、保留仍在房间内的真人成员，房间回到 WAITING 供「再来一局」复用（无真人剩余才删除）；历史记录使用 `games.room_name` 快照。广播 `game_started`（room 频道）。响应：
```json
{ "game_id": 10, "game": { "id": 10, "room_id": 1, "keyword": "月", "bot_difficulty": "NORMAL", "current_player_id": 2,
  "player1": {"id":1,"username":"userA"}, "player2": {"id":2,"username":"userB"},
  "timeout_seconds": 60, "turn_number": 1, "turn_started_at": "...", "turn_deadline": "...",
  "turn_deadline_ms": 1799999999999, "started_at": "...", "server_time_ms": 1799999900000 } }
```

## 5. 游戏 API

对局对象（Detail）：
```json
{
  "id": 10, "room_id": 1, "room_name": "明月几时有", "keyword": "月",
  "bot_difficulty": null,
  "status": "PLAYING",
  "player1": {"id":1,"username":"userA","is_bot":false}, "player2": {"id":2,"username":"userB","is_bot":false},
  "current_player_id": 2, "turn_number": 3,
  "timeout_seconds": 60, "turn_started_at": "...", "turn_deadline": "...", "turn_deadline_ms": 1799999999999,
  "winner_id": null, "loser_id": null, "end_reason": null,
  "started_at": "...", "finished_at": null, "duration_seconds": null,
  "server_time": "...", "server_time_ms": 1799999900000,
  "moves": [
    { "id": 1, "player_id": 1, "player": {"id":1,"username":"userA"},
      "submitted_text": "明月几时有，把酒问青天。", "normalized_text": "明月几时有，把酒问青天。",
      "matched_text": "明月几时有把酒问青天", "is_valid": true, "error_type": null,
      "error_reason": null, "poem_line_id": 100, "line_count": 2,
      "poem": {"id": 50, "title": "水调歌头·明月几时有", "author": "苏轼", "dynasty": "宋"},
      "display_text": "明月几时有，把酒问青天。",
      "turn_number": 1, "submitted_at": "..." }
  ]
}
```
- 访问前执行惰性超时检查（可能已转为 FINISHED）。
- 已结束对局含 `winner_id/loser_id/end_reason/finished_at/duration_seconds` 与 `moves` 全量记录（含无效致负一手）。
- `room_name` 来自 `games` 表的房间名称快照；`room_id` 仅作记录引用（房间解散删除后 `GET /api/rooms/{room_id}` 返回 404/2001，房间号也可能被新房间复用），对局详情与历史不受影响。

### GET /api/games?page=1&page_size=10
当前用户参与的对局，按创建时间倒序；对其中进行中的对局先做惰性超时检查。列表项：
```json
{ "id": 10, "room_id": 1, "room_name": "...", "keyword": "月", "bot_difficulty": "EASY", "status": "FINISHED",
  "opponent": {"id":2,"username":"userB"}, "my_result": "WIN",
  "winner_id": 1, "loser_id": 2, "end_reason": "TIMEOUT",
  "timeout_seconds": 60, "started_at": "...", "finished_at": "...", "created_at": "..." }
```
`my_result`：`WIN` / `LOSE` / `null`（进行中）；`opponent` 与对局 `player1/player2`、`moves[].player` 均含 `avatar_url` 与 `is_bot` 标识（人机对局为机器人）。

### GET /api/games/{game_id}
仅参与者（否则 3002；不存在 3001）。响应 `data`：对局对象。

### POST /api/games/{game_id}/submit
请求：`{ "content": "明月几时有，把酒问青天。", "request_id": "8c9f...uuid" }`
- `request_id` 必填（1~64 字符，UUID）；`content` 字符串（原始 ≤100 字符、汉字 ≤50）。
- 同一 `request_id` 重放：返回首次响应快照，不产生任何新记录/广播。
- 处理顺序见 ARCHITECTURE.md §4.5。

有效提交响应 `code=0`：
```json
{ "valid": true,
  "move": { "id": 1, "submitted_text": "...", "matched_text": "...", "display_text": "...",
            "poem": {"id": 50, "title": "...", "author": "...", "dynasty": "..."},
            "poem_line_id": 100, "line_count": 2, "turn_number": 1, "submitted_at": "..." },
  "game": { "id": 10, "turn_number": 2, "current_player_id": 1,
            "turn_deadline": "...", "turn_deadline_ms": 1799999999999, "server_time_ms": 1799999900000 } }
```
无效诗句判负响应 `code=0`（游戏已结束）：
```json
{ "valid": false, "error_type": "POEM_NOT_FOUND",
  "error_reason": "诗句不存在于诗词库中", "game": { "...完整已结束对局对象..." } }
```
`error_type` ∈ `POEM_NOT_FOUND` / `KEYWORD_MISSING` / `DUPLICATE` / `TIMEOUT`（超时后提交先结算 TIMEOUT，不记错题）。
业务错误（非 0，无副作用）：3001 / 3002 / 3003 / 3004 / 1000（空输入等）。

### POST /api/games/{game_id}/resign
请求：`{ "request_id": "uuid" }`
仅当前行动玩家且 PLAYING 可成功；立即结算 `RESIGNED`（loser=本人，winner=对手）。响应 `code=0`：
```json
{ "resigned": true, "game": { "...完整已结束对局对象..." } }
```
- 游戏已因本人 RESIGNED 结束：幂等返回已结束状态（`resigned: true` + game）。
- 其他已结束情形 → 3003；非当前玩家 → 3004；非参与者 → 3002；超时优先（惰性检查先结算 TIMEOUT，返回 3003 带已结束信息，不覆盖）。

### POST /api/games/{game_id}/rematch
仅该局参与者（非参与者 3002）；对局须已结束（否则 3003）；原房间须仍存在且未被新房间复用、当前用户仍在房间内（房间已解散/原房间结束 2001；已离开房间 2005）。
- 复用当前房间进入 `WAITING` 等待状态，**不会自动开局**（即使房间内已有两名玩家，也需房主调用 `POST /api/rooms/{room_id}/start`）；上一局为人机对局时残留机器人成员会被移出，不会自动邀请机器人。
- 成功后广播 `rematch_requested`（room 频道，载荷 `{room_id, room, requested_by}`），结果页据此回到等待房间；房主可在等待页邀请机器人或点击开始游戏。
- 若其他玩家已先在房间内开始下一局（房间 PLAYING 且存在进行中对局），幂等返回当前对局 `{started: true, game_id, game, room}`；否则响应 `{ "started": false, "game_id": null, "game": null, "room": { ...房间对象... } }`。

## 6. 错题本 API

错题对象：
```json
{ "id": 5, "game_id": 10, "keyword": "月",
  "original_input": "床前明月光", "normalized_input": "床前明月光",
  "error_type": "KEYWORD_MISSING", "error_reason": "诗句不包含本局令字「月」",
  "poem_line_id": 321, "poem": {"id": 60, "title": "...", "author": "...", "dynasty": "..."},
  "created_at": "..." }
```

### GET /api/mistakes?page=1&page_size=10&keyword=&error_type=
仅本人记录，按时间倒序，支持令字筛选与错误类型筛选（POEM_NOT_FOUND/KEYWORD_MISSING/DUPLICATE）。响应分页结构。

### GET /api/mistakes/{mistake_id}
仅本人；不存在或非本人一律 4001（不泄露他人数据）。

### DELETE /api/mistakes/{mistake_id}
仅本人；硬删除。响应 `data: null`。

### DELETE /api/mistakes（清空错题本）
清空当前登录用户的全部错题记录（不影响其他用户；重复调用幂等）。响应 `data`：`{ "deleted": 3 }`。未登录 401。

## 7. 个人中心 API

### GET /api/users/profile
响应：`{ "id": 1, "username": "...", "avatar_url": "/api/users/avatars/..." | null, "is_active": true, "created_at": "...", "updated_at": "..." }`
`avatar_url` 为 null 时前端按用户名自动生成默认头像（用户名首字 + 稳定配色）。

### POST /api/users/avatar（上传自定义头像，需登录）
`multipart/form-data`，文件字段名 `avatar`（兼容 `file`）。支持 PNG / JPG / WebP / GIF（按文件头识别），大小上限默认 2MB（`AVATAR_MAX_BYTES` 可配）。
保存为随机文件名至 `AVATAR_UPLOAD_DIR`（默认 `backend/data/avatars/`），替换时删除旧头像文件；响应 `data`：个人资料对象（含新的 `avatar_url`）。校验失败返回 400/1000。

### DELETE /api/users/avatar（恢复自动生成的默认头像，需登录）
删除自定义头像文件并清空 `avatar_url`（幂等）；响应 `data`：个人资料对象（`avatar_url: null`）。

### GET /api/users/avatars/{filename}（公开读取头像文件）
无需登录，供 `<img>` 直接加载；文件不存在返回 404。头像地址同时出现在房间成员/房主、大厅列表、对局玩家、行动记录、历史对手等用户公开信息中（`avatar_url` 字段）。

### GET /api/users/statistics
```json
{ "total_games": 12, "wins": 7, "losses": 5, "win_rate": 0.5833,
  "valid_submissions": 34, "mistake_count": 3 }
```
口径：total_games=已结束对局数；win_rate=wins/total_games（无对局为 0，四位小数）；valid_submissions=count(game_moves is_valid=1)；mistake_count=count(mistakes)。

## 8. 诗词 API

### GET /api/poems/search?q=&title=&author=&dynasty=&content=&keyword=&page=1&page_size=10
- `q`：综合模糊（题名/作者/正文）；`title`/`author`/`content`：包含匹配；`dynasty`：精确；`keyword`：单字，返回含该字诗句的作品。
- 列表项：`{ "id", "title", "author", "dynasty", "genre", "content", "line_count", "verification_status", "created_by": {"id","username"} | null, "can_manage": false }`（`can_manage` 仅对本人添加的作品为 true）

### GET /api/poems/keywords?search=&playable_only=true&page=1&page_size=50
- 默认仅可玩令字（`is_playable=1`）；`playable_only=false` 可查全部字符。
- 列表项：`{ "character": "月", "line_count": 5123, "is_playable": true }`

### GET /api/poems/keyword/{character}
- 单汉字参数（否则 1000）；返回含该字的诗句（通过 poem_line_keywords 索引）。不存在于索引 → 5002。
- 列表项：`{ "poem_line_id", "line_index", "original_text", "match_text", "poem": {id,title,author,dynasty} }`

### GET /api/poems/{poem_id}
```json
{ "id": 50, "title": "...", "author": "...", "dynasty": "...", "genre": "...",
  "content": "...", "normalized_content": "...", "source": "...",
  "quality_flag": "OK", "quality_note": null,
  "created_by": { "id": 3, "username": "alice" }, "can_manage": true,
  "lines": [ { "id": 100, "line_index": 0, "original_text": "...", "normalized_text": "...", "match_text": "..." } ],
  "sources": [ { "source_name": "chinese-poetry", "source_url": "...", "source_type": "github_dataset",
                 "source_version": "b8594f8...", "source_revision": null,
                 "license": "MIT (repository) / upstream text licensing separate",
                 "base_edition": null, "verification_status": "UNVERIFIED",
                 "verification_note": "...", "fetched_at": "...", "verified_at": null } ],
  "verification_status": "UNVERIFIED",
  "created_at": "..." }
```
系统导入作品的 `created_by` 为 null、`can_manage` 为 false。错误：5001。

### GET /api/poems/mine?page=1&page_size=10
当前登录用户自己添加的诗词列表（按创建时间倒序、id 倒序），列表项同搜索接口并附带 `created_at`、`source`。未登录 401。

### POST /api/poems（添加诗词到题库）
请求（字段按 poems 表用户可编辑字段设计）：
```json
{ "title": "静夜思", "author": "李白", "dynasty": "唐", "genre": "诗",
  "source": "原创投稿（选填，默认「用户投稿」）", "content": "床前明月光，疑是地上霜。\n举头望明月，低头思故乡。" }
```
- `title` 必填 1~255；`author` 选填（留空记为「佚名」，≤120）；`dynasty` 必填 ≤30；`genre` 必填 ≤30；`source` 选填 ≤255；`content` 必填 ≤5000 字符，须可拆分为至少 1 句且每句汉字 ≤80（每句以句读标点断句）。
- 服务端自动生成 `normalized_content`、`content_hash`、拆分诗句 `poem_lines`、令字关联 `poem_line_keywords`、`poem_sources`（用户投稿，UNVERIFIED）并同步 `keywords.line_count/is_playable`；添加后立即进入诗词库、可用于普通对局匹配与机器人选句。相同 `(title, author, content_hash)` 已存在 → 409/5003。
- 响应 `data`：作品详情（同 GET /api/poems/{poem_id}）。错误：1000 / 5003。

### PUT /api/poems/{poem_id}（修改自己添加的诗词）
- 仅创建者可修改（否则 403/5004；系统导入作品不可修改；不存在 404/5001）。
- 请求字段同 POST（可只传需修改的字段，未传字段沿用原值）。修改正文时重建诗句与关键词索引（旧的 `game_moves`/`mistakes` 引用自动置空，历史提交文本仍保留）；重复作品 → 409/5003。
- 响应 `data`：更新后的作品详情。

### DELETE /api/poems/{poem_id}（删除自己添加的诗词）
- 仅创建者可删除（否则 403/5004；不存在 404/5001）。
- 删除作品、诗句、来源、令字关联并回退 `keywords.line_count/is_playable`；历史对局行动与错题本中对诗句行的外键引用置空（历史记录仍可查看原始提交文本）。响应 `data: null`。

## 9. 数据管理

系统题库的导入、校验、报告通过 `backend/scripts/` 命令行脚本完成（见 DATA_SOURCES.md / DATA_QUALITY.md）；用户个人投稿通过上述 `/api/poems` 接口管理（每个用户只能修改/删除自己添加的作品）。

## 10. WebSocket 事件（Socket.IO）

- 连接：`io(url, { auth: { token: "<JWT>" } })`；未通过 JWT 校验直接拒绝连接并断开。
- 客户端 → 服务端：`join_room { room_id }`、`leave_room { room_id }`（仅订阅/取消订阅房间频道，需成员校验）。
- 频道：`room:{room_id}`（房内成员事件：player_joined / player_left / room_updated / game_started）；`game:{game_id}`（对局事件）。
- 服务端 → 客户端事件与载荷矩阵见 ARCHITECTURE.md §8。要点：
  - `game_started`、`poem_submitted`、`poem_rejected`、`turn_changed`、`countdown_update`、`game_timeout`、`player_resigned`、`game_finished`、`state_sync`。
  - 所有载荷带 `server_time_ms`；回合相关载荷带 `turn_deadline_ms` / `turn_deadline`。
  - `game_started` 载荷同时含 `id` 与 `game_id`；`game_finished` 携带完整对局对象（含 moves）；`poem_rejected` 携带 `error_type/error_reason/submitted_text`。
  - 重连：客户端 `connect` 后再次 `join_room`，服务端回推 `state_sync`（房间/对局快照）与 `countdown_update`。
  - 客户端无权订阅房间频道时收到单播 `action_error {code, message}`（如非成员 join_room → code 2005）。
  - 错题详情接口额外返回 `poem_line_text`（关联诗句原文）；错题对象含 `poem`（关联作品简介，可为 null）。
