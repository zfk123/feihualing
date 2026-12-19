# 数据来源与采集方案（DATA_SOURCES）

## 1. 数据原则

- 只使用真实、可追溯的古诗词数据，**禁止使用 AI 生成/编造诗句填充题库**，禁止编造作者、作品名、朝代、出处，禁止按搜索引擎摘要拼凑整首。
- 原始数据文件保留不修改（`backend/data/raw/`）；入库时原始正文 `poems.content` 不做任何改写。
- 每条作品记录其数据来源（`poem_sources`），来源许可与内容核验状态**分开记录**。
- 未经核验的数据一律标记 `UNVERIFIED`；不把数据集宣传为经过学术校勘的权威文本。

## 2. 来源一：chinese-poetry（主数据源）

- 仓库：https://github.com/chinese-poetry/chinese-poetry
- 本次固定版本：commit `b8594f81a89752241442f2ce267d6f66f96704ee`（2026-12-16 拉取；2026-12-18 按仓库全部诗词/文集数据目录补全稀疏检出并刷新 `manifest.json`，写入 source_version）
- 许可：MIT License（Copyright (c) 2016 JackeyGao），详见仓库 `LICENSE`（已原样复制到 `backend/data/raw/chinese-poetry/LICENSE`）。
  - **重要**：MIT 许可覆盖的是该仓库的数据整理成果；README 自述"数据来源于互联网"，其上游文本的版权/校勘状态不由 MIT 许可担保。因此所有导入记录 `verification_status = UNVERIFIED`，`license` 字段写为 `MIT (repository) / upstream text licensing separate`。
- 数据组织：按数据集分目录，JSON 数组，每文件 ≤1000 条。

### 2.1 采用的数据集（题库范围：诗、词、曲）

| 数据集 | 文件模式 | 条数* | dynasty | genre | 字段映射 |
|---|---|---|---|---|---|
| 全唐诗 | `全唐诗/poet.tang.*.json`（58 文件） | 57,607 | 唐 | 诗 | title←title, author←author, paragraphs←paragraphs |
| 唐诗三百首 | `全唐诗/唐诗三百首.json` | 366 | 唐 | 诗 | 同上（tags 记入 base_edition） |
| 全宋诗 | `全唐诗/poet.song.*.json`（255 文件） | 254,248 | 宋 | 诗 | title, author, paragraphs（tags 为主题/年级标签，忽略） |
| 唐诗补录 | `全唐诗/唐诗补录.json` | 1 | 唐 | 诗 | title（空→无题）, author, paragraphs；`notes` 记入 base_edition |
| 御定全唐詩 | `御定全唐詩/json/*.json`（900 文件/卷） | 43,103 | 唐 | 诗 | title, author, paragraphs；`volume`→base_edition；biography/notes 忽略 |
| 水墨唐诗 | `水墨唐诗/shuimotangshi.json` | 176 | 唐 | 诗 | title, author, paragraphs；prologue 赏析忽略；base_edition=`水墨唐诗` |
| 全宋词 | `宋词/ci.song.*.json`（23 文件） | 21,053 | 宋 | 词 | title←rhythmic（词牌）, author, paragraphs |
| 宋词三百首 | `宋词/宋词三百首.json` | 280 | 宋 | 词 | 同上（tags 记入 base_edition） |
| 花间集（五代） | `五代诗词/huajianji/huajianji-[1-9x]-juan.json`（10 文件） | 497 | 五代 | 词 | title←title, author, paragraphs |
| 南唐二主词 | `五代诗词/nantang/poetrys.json` | 45 | 五代 | 词 | title←title（空则 rhythmic）, author, paragraphs |
| 元曲 | `元曲/yuanqu.json` | 11,057 | 元（`yuan`→`元`） | 曲 | title, author, paragraphs |
| 诗经 | `诗经/shijing.json` | 305 | 先秦 | 诗经 | title（+chapter/section 记入 base_edition）, author="佚名", content |
| 楚辞 | `楚辞/chuci.json` | 65 | 先秦 | 楚辞 | title, author, content |
| 曹操诗集 | `曹操诗集/caocao.json` | 26 | 汉 | 诗 | title, author="曹操", paragraphs |
| 纳兰性德诗集 | `纳兰性德/纳兰性德诗集.json` | 258 | 清 | 词/诗（标题含"·"为词，否则诗） | title, author, para（注意字段名是 `para`） |

\* 导入前原始条数；实际入库数见导入报告（去重与异常过滤后）。全部 1,256 个数据文件、389,087 条原始记录；去重合并后入库 385,611 部作品（诗 352,277、词 21,915、曲 11,049、诗经 305、楚辞 65）。

已知数据特征（写入 DATA_QUALITY.md）：
- **繁简混存**：`全唐诗`、`唐诗三百首`、`全宋诗`、`御定全唐詩` 等为繁体字；`宋词`、`元曲`、`诗经`、`楚辞`、`花间集`、`纳兰性德` 等为简体字。按任务书不得改动汉字，本系统不做繁简转换，原样入库、原样匹配。
- 全唐诗 README 自述"还有大量错误需要更改" → 更进一步说明只能标 UNVERIFIED。
- 花间集 README 提示可能与全唐诗、全宋词重复 → 属正常现象，按幂等规则与疑似重复组标记处理；`御定全唐詩` 是《全唐诗》的另一整理版本，与 `全唐诗/poet.tang` 有 2,757 条完全一致记录合并为多来源，其余 40,337 条作为独立版本保留。
- `五代诗词/huajianji/huajianji-0-preface.json` 为《花间集序》散文，**非诗词内容**，不导入（记录为排除项）。
- 元曲存在 `paragraphs` 为空的记录（143 条）、全唐诗有 4 条空段落、全宋诗有 23 条空段落 → 标记异常，不进入可匹配诗句。
- `唐诗补录` 仅 1 条且标题为空 → 归为"无题"并标记异常。

### 2.2 未采用/排除的数据（非诗、词、曲或非正文）

| 目录 / 文件 | 原因 |
|---|---|
| `蒙学/`（13 文件） | 蒙学读物（三字经/千字文/弟子规/古文观止等），非诗、词、曲，不纳入飞花令题库 |
| `四书五经/`（3 文件） | 儒家经典散文/语录，非诗、词、曲 |
| `论语/`（1 文件） | 语录体经典，非诗、词、曲 |
| `幽梦影/`（1 文件） | 清代小品文集，非诗、词、曲 |
| `全唐诗/authors.tang.json`、`全唐诗/authors.song.json` | 作者简介元数据，非诗词正文 |
| `全唐诗/表面结构字.json` | 汉字字形/Unicode 映射元数据，非诗词正文 |
| `全唐诗/error/`（315 个文件） | 上游错误标注/纠错记录，非诗词正文 |
| `宋词/author.song.json`、`宋词/ci.db`、`宋词/UpdateCi.py`、`宋词/main.py` | 作者元数据 / 中间 SQLite 库 / 更新与示例脚本 |
| `五代诗词/huajianji/huajianji-0-preface.json` | 《花间集序》为散文，非诗词正文 |
| `五代诗词/nantang/authors.json`、`intro.json` | 作者/简介元数据，非诗词正文 |
| `strains/`（314 文件） | 诗词平仄标注目录（与诗句一一对应的附加标注，非诗词正文） |
| `rank/`（338 文件） | 诗词搜索热度排行统计，非诗词正文 |
| `loader/`、`images/`、`.github/` 等 | 数据加载示例代码、图片与仓库配置，非数据 |

> 2026-12-18 调整：题库限定为诗、词、曲后，已从 SQLite/MySQL 中清理上述非诗、词、曲数据集对应的 1,025 部作品（蒙学 770、四书五经 16、论语 20、幽梦影 219）及其 57,384 条诗句、270,776 条诗句-令字关联与对应来源行，并重建令字索引、质量报告与 MySQL 统计。

### 2.3 来源记录（poem_sources）写入规则

- `source_name = 'chinese-poetry'`
- `source_url = https://github.com/chinese-poetry/chinese-poetry/blob/<commit>/<urlencoded 文件路径>`（如 `.../blob/b8594f8.../全唐诗/poet.tang.0.json`；同时 manifest 保存 raw 地址）
- `source_type = 'github_dataset'`
- `source_version = <commit SHA>`（b8594f81a89752241442f2ce267d6f66f96704ee）
- `source_revision = NULL`（git 文件级修订见仓库历史）
- `license = 'MIT (repository) / upstream text licensing separate'`
- `base_edition`：诗经 `chapter·section`（如 `国风·周南`）、楚辞 `section`、唐诗三百首/宋词三百首 `tags`、唐诗补录 `notes`、御定全唐詩 `volume`（如 `卷一`）、水墨唐诗 `水墨唐诗`、其他可空
- `verification_status = 'UNVERIFIED'`，`verification_note = '来自 chinese-poetry 数据集整理，未经学术校勘核验'`
- `fetched_at = 下载时间`，`verified_at = NULL`

## 3. 来源二：xu-520/Poetry-1（扩展题库）

- 仓库：https://github.com/xu-520/Poetry-1
- 固定版本：commit `0039c6937cd4bfcf16293521eb9fc2a890d6bd3b`（`download_poetry1.py` 浅克隆到 `backend/data/raw/poetry-1/`，原样保存并写入 `data/raw/poetry1_manifest.json`）
- 许可：MIT License（Copyright (c) 2018 Werner）；README 自述"数据来源于互联网"，上游文本版权与校勘状态不由此担保；与 chinese-poetry 相同，`license` 记为 `MIT (repository) / upstream text licensing separate`，所有导入记录标记 `UNVERIFIED`。
- 数据格式：34 个 CSV 文件（按朝代分文件，如 `唐.csv`、`宋_1.csv`~`宋_4.csv`、`明_1.csv`~`明_4.csv`、`清_1.csv`~`清_2.csv`、`近现代.csv`、`当代.csv` 等），UTF-8 BOM，四列：`题目,朝代,作者,内容`；另含 `cipai_2.txt`（1,664 个词牌/曲牌名，用于文体启发式判断）。README 统计共 85 万余首，实测 CSV 数据行 853,389 行。
- 数据质量与原样保留：
  - 上游说明部分生僻字（utf8mb4）以 `?` 替代，原样保留；
  - 7 行为上游 CSV 引号/换行损坏导致的错位记录（`内容` 为空），导入时跳过并计数（`skipped_malformed=7`），不伪造内容；
  - 其余 853,382 行均有题目/朝代/作者/内容；作者最长 8 字符、题目最长 200 字符、朝代最长 7 字符、正文最长 21,848 字符；
  - 不修改原文汉字与标点；`content` 仅去除首尾空白。
- **去重规则（重点）**：以 **OpenCC t2s 简繁归一后的纯汉字正文** 作为正文指纹（去除标点/空白/换行，忽略简繁差异），并辅以规范化 `(题目, 作者, 正文)` 精确键选择归并目标：
  1. 与现有题库（含 chinese-poetry 与之前导入数据）正文指纹相同 → 不新增作品，为命中的既有作品补充一条 `Poetry-1` 来源记录；若 `(题目, 作者, 正文)` 归一后完全一致则归并到对应作品，否则归并到该正文指纹对应的首个作品；
  2. 与本数据集已导入作品正文指纹相同 → 内部去重，仅补充来源到首次出现的作品；
  3. 实测：853,389 行中，损坏跳过 7 行、与现有题库重复 **226,388** 行（其中规范化三元组完全一致 122,571 行、仅正文相同 103,817 行）、Poetry-1 内部重复 **102** 行，最终新增作品 **626,892** 部，新增 `poem_sources` 来源记录 853,284 条（同文件同作品同 URL 的重复来源行被唯一约束忽略）。
- **文体判定**：Poetry-1 无文体列；按 `cipai_2.txt` 词牌/曲牌表匹配标题（整标题或按 `·`/`•`/空格/`：` 等切分后的词段）：命中且朝代含"元"→ `曲`；命中其他朝代 → `词`；否则 → `诗`。新增作品的文体分布为诗 557,951、词 62,178、曲 6,770（最终合并题库见 DATA_QUALITY.md）。
- 来源记录（`poem_sources`）：
  - `source_name = 'Poetry-1'`
  - `source_url = https://github.com/xu-520/Poetry-1/blob/<commit>/<urlencoded CSV 文件名>`（如 `.../blob/0039c693.../%E5%94%90.csv`）
  - `source_type = 'github_dataset'`、`source_version = <commit>`、`source_revision = NULL`
  - `license = 'MIT (repository) / upstream text licensing separate'`、`base_edition = NULL`
  - `verification_status = 'UNVERIFIED'`、`verification_note = '来自 xu-520/Poetry-1 数据集整理，未经学术校勘核验'`
- 脚本：`download_poetry1.py`（浅克隆 + `poetry1_manifest.json`）；`import_poetry1.py`（加载现有题库去重索引、逐文件流式导入、批量写 `import_runs`，可重跑幂等）。

## 4. 来源三：中国哲学书电子化计划（ctext.org）— 仅作为核验参考

- 网站：https://ctext.org/ ；数字人文：https://ctext.org/digital-humanities ；API：https://ctext.org/tools/api
- 许可/条款：内容与 API 受 ctext 网站使用条款约束；其 API 有访问频率与用途限制，禁止未经许可的大规模爬取、批量复制全文或绕过访问限制。
- 本项目的用法：**不进行任何程序化抓取**。仅在文档层面作为出处核对的人工参考来源（用户在人工核验时可自行查询），不进入自动化管道。DATA_SOURCES 记录其存在与限制，符合"了解许可与使用条件后再决定用法"的要求。

## 5. 来源四：维基文库（Wikisource）— 可选抽样核验

- 网站：https://zh.wikisource.org/ ，官方 MediaWiki API：`https://zh.wikisource.org/w/api.php`
- 许可：各页面底本与许可不同（页脚/页面头部标注，如 PD-old、CC 等），按具体页面核查；记录页面标题、URL、revision id、底本说明。
- 本项目的用法：提供**可选脚本** `scripts/verify_with_wikisource.py`，仅对**少量抽样作品**（默认 ≤10 首，可配置；请求间隔 ≥1s，带说明性 User-Agent）通过 MediaWiki API（`action=query&prop=revisions&rvprop=ids|timestamp` 等）获取页面元数据，核对其正文包含关系后：
  - 追加一条 `poem_sources` 记录：`source_name='wikisource'`, `source_url='https://zh.wikisource.org/wiki/<页面名>'`, `source_type='mediawiki_api'`, `source_revision=<revid>`, `license='页面标注（按页面核查）'`, `base_edition=<页面标注>`, `verification_status='VERIFIED'`（或 `DISPUTED`/`REJECTED` 按核对结果）, `verification_note`, `verified_at=now`。
  - 不批量复制全文；仅对已入库的少量抽样作核验示范，展示 VERIFIED/DISPUTED/REJECTED 状态流转。默认关闭、需显式运行。

## 6. 数据采集工作流（脚本：backend/scripts/）

```
download_poetry.py      ① 下载 chinese-poetry 诗/词/曲原始数据（git sparse clone + manifest，原样保存）
import_poetry.py        ②③④ 解析作品字段、清洗、建 poems/poem_sources（幂等分批）
download_poetry1.py     ①b 下载 xu-520/Poetry-1 CSV 原始数据（git shallow clone + poetry1_manifest.json）
import_poetry1.py       ②b 去重导入 Poetry-1（OpenCC 简繁归一正文指纹+三元组，合并重复来源）
normalize_poems.py      ④ 生成 normalized_content（标点/空白规范化，不改汉字）
split_poem_lines.py     ⑤ 拆分诗句（original_text/normalized_text/match_text，保留顺序与标点）
build_keyword_index.py  ⑥ 令字索引（keywords + poem_line_keywords）
validate_poetry.py      ⑦ 数据质量检查（异常标记/清点，不删除原文）
generate_import_report.py ⑨ 导入报告（JSON + Markdown）
verify_with_wikisource.py （可选）维基文库抽样核验
```

- **① download_poetry.py**：使用 `git clone --depth 1 --filter=blob:none --sparse` 于 `data/raw/chinese-poetry/`，`git sparse-checkout set --no-cone` 只检出诗、词、曲数据集（1,256 个数据文件，规避 GitHub API 60 次/小时限流；不检出蒙学/四书五经/论语/幽梦影等非诗、词、曲文集，也不检出 error/、authors、strains、rank 等非正文目录）；记录 `git rev-parse HEAD` → `data/raw/manifest.json`（repo URL、commit、fetched_at、文件清单、大小）；LICENSE/README 保留在仓库内。支持重复执行（已存在则重新应用稀疏规则或 `--force` 重拉）。
- **② import_poetry.py**：`--dataset` 可选，逐文件读取解析（字段映射见 §2.1），content = `\n`.join(paragraphs)，`content_hash = sha256(content 统一 \n 后)`，按 `(title, author, content_hash)` 幂等插入 poems，poem_sources 按 `(poem_id, source_name, source_url)` 幂等插入；每文件一个事务批次（失败可从中断处继续）；每批次写 `import_runs`；同文本多来源合并为多 source 行；题同名近但文本不同的作品均导入（疑似重复组记入报告）。
- **①b/②b download_poetry1.py / import_poetry1.py**：下载并去重导入 xu-520/Poetry-1（见 §3）；`import_poetry1.py` 在 SQLite 暂存库上运行，需要 `opencc-python-reimplemented`（已加入 requirements），先为现有作品建立简繁归一正文指纹与 `(题目, 作者, 正文)` 索引，再逐 CSV 导入新作品并补充来源，写入 `import_runs`（dataset=`Poetry-1`）。
- **④ normalize_poems.py**：对 `normalized_content` 为空的作品生成规范化正文：统一全半角标点与空白，换行保留为段落分隔；**不改动任何汉字**，不修改原始 `content`。可重复执行（只处理为空的）。
- **⑤ split_poem_lines.py**：按句读标点（`，。！？；：、,.;!?:\n` 等）拆句；每条 `original_text` 为该句原文（保留句末标点），`normalized_text`、`match_text`（仅汉字）；`line_index` 从 0 递增；已有诗句的作品跳过（幂等）。无汉字或不可拆分的作品标记 anomaly 且不产生诗句。
- **⑥ build_keyword_index.py**：统计每条诗句的去重汉字 → upsert keywords（character, line_count）；生成 `poem_line_keywords`（`INSERT OR IGNORE`）；`is_playable = line_count >= 20`（环境变量 `KEYWORD_PLAYABLE_MIN_LINES` 可配）。批量 executemany、分批提交，重复执行结果一致（先清空重建或增量 upsert，见脚本实现）。
- **⑦ validate_poetry.py**：检查空作品/空作者/异常字符（非汉字异常符号）/重复记录（同 hash、同题近文疑似重复组）/不可拆/超短超长句；输出问题清单 JSON；异常记录保留在库中并以 `quality_flag='ANOMALY'`+`quality_note` 标记。
- **⑨ generate_import_report.py**：汇总 DB 与 import_runs/manifest → `data/reports/import_report_<timestamp>.{json,md}`：数据来源、版本、获取时间、原始文件数、原始作品数、清洗后作品数、诗句总数、作者数、各朝代/文体作品数、重复记录数、异常数、待核验数（UNVERIFIED 计数）、失败数。

## 7. 合规检查清单

- [x] 阅读 chinese-poetry README/LICENSE 并记录版本、许可、数据特征（繁体/简体、已知错误自述）
- [x] 阅读 xu-520/Poetry-1 README/LICENSE 并记录版本、许可、数据特征（CSV 四列、生僻字 `?` 说明、损坏行跳过、按简繁归一正文去重）
- [x] 原始文件保留不修改，manifest 可追溯（commit + URL + 时间）
- [x] 未使用任何 AI 生成内容；未编造作者/朝代/出处
- [x] 不抓取 ctext.org；只在文档说明其条款限制
- [x] 维基文库仅通过官方 MediaWiki API 限量抽样核验，保留页面标题/URL/revision id/许可说明
- [x] 来源许可与核验状态分开存储（poem_sources.license / verification_status / verification_note）
- [x] 所有 chinese-poetry 记录默认 UNVERIFIED；不宣称权威校勘
