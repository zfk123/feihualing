# 数据来源与采集方案（DATA_SOURCES）

## 1. 数据原则

- 只使用真实、可追溯的古诗词数据，**禁止使用 AI 生成/编造诗句填充题库**，禁止编造作者、作品名、朝代、出处，禁止按搜索引擎摘要拼凑整首。
- 原始数据文件保留不修改（`backend/data/raw/`）；入库时原始正文 `poems.content` 不做任何改写。
- 每条作品记录其数据来源（`poem_sources`），来源许可与内容核验状态**分开记录**。
- 未经核验的数据一律标记 `UNVERIFIED`；不把数据集宣传为经过学术校勘的权威文本。

## 2. 来源一：chinese-poetry（主数据源）

- 仓库：https://github.com/chinese-poetry/chinese-poetry
- 本次固定版本：commit `b8594f81a89752241442f2ce267d6f66f96704ee`（2026-12-16 拉取，写入 `manifest.json` 与 source_version）
- 许可：MIT License（Copyright (c) 2016 JackeyGao），详见仓库 `LICENSE`（已原样复制到 `backend/data/raw/chinese-poetry/LICENSE`）。
  - **重要**：MIT 许可覆盖的是该仓库的数据整理成果；README 自述"数据来源于互联网"，其上游文本的版权/校勘状态不由 MIT 许可担保。因此所有导入记录 `verification_status = UNVERIFIED`，`license` 字段写为 `MIT (repository) / upstream text licensing separate`。
- 数据组织：按数据集分目录，JSON 数组，每文件 ≤1000 条。

### 2.1 采用的数据集（已确认范围：唐诗 + 宋词 + 经典小集）

| 数据集 | 文件模式 | 条数* | dynasty | genre | 字段映射 |
|---|---|---|---|---|---|
| 全唐诗 | `全唐诗/poet.tang.*.json`（58 文件） | 57,607 | 唐 | 诗 | title←title, author←author, paragraphs←paragraphs |
| 唐诗三百首 | `全唐诗/唐诗三百首.json` | 366 | 唐 | 诗 | 同上（tags 忽略） |
| 全宋词 | `宋词/ci.song.*.json`（23 文件） | 21,053 | 宋 | 词 | title←rhythmic（词牌）, author, paragraphs |
| 宋词三百首 | `宋词/宋词三百首.json` | 280 | 宋 | 词 | 同上 |
| 花间集（五代） | `五代诗词/huajianji/huajianji-[1-9x]-juan.json`（10 文件） | 497 | 五代 | 词 | title←title, author, paragraphs |
| 南唐二主词 | `五代诗词/nantang/poetrys.json` | 45 | 五代 | 词 | title←title（空则 rhythmic）, author, paragraphs |
| 元曲 | `元曲/yuanqu.json` | 11,057 | 元（`yuan`→`元`） | 曲 | title, author, paragraphs |
| 诗经 | `诗经/shijing.json` | 305 | 先秦 | 诗经 | title（+chapter/section 记入 base_edition）, author="佚名", content |
| 楚辞 | `楚辞/chuci.json` | 65 | 先秦 | 楚辞 | title, author, content |
| 曹操诗集 | `曹操诗集/caocao.json` | 26 | 汉 | 诗 | title, author="曹操", paragraphs |
| 纳兰性德诗集 | `纳兰性德/纳兰性德诗集.json` | 258 | 清 | 词/诗（标题含"·"为词，否则诗） | title, author, para（注意字段名是 `para`） |

\* 导入前原始条数；实际入库数见导入报告（去重与异常过滤后）。

已知数据特征（写入 DATA_QUALITY.md）：
- **全唐诗与唐诗三百首为繁体字**（数据集 README 明示"繁体存储"），宋词/宋诗/元曲/诗经/纳兰等为简体字。按任务书不得改动汉字，本系统不做繁简转换，原样入库、原样匹配。
- 全唐诗 README 自述"还有大量错误需要更改" → 更进一步说明只能标 UNVERIFIED。
- 花间集 README 提示可能与全唐诗、全宋词重复 → 属正常现象，按幂等规则与疑似重复组标记处理。
- `五代诗词/huajianji/huajianji-0-preface.json` 为《花间集序》散文，**非诗词内容**，不导入（记录为排除项）。
- 元曲存在 `paragraphs` 为空的记录（约 143 条）、全唐诗有 4 条空段落 → 标记异常，不进入可匹配诗句。

### 2.2 未采用的数据（与范围决策一致）

| 目录 | 原因 |
|---|---|
| `全唐诗/poet.song.*.json`（宋诗，约 25 万首，255 文件） | 用户确认数据范围不含宋诗；避免体积与导入耗时 |
| `御定全唐詩/` | 《全唐诗》另一版本（900 卷），与 `poet.tang` 大规模重复 |
| `水墨唐诗/` | 与唐诗重复的选本（仅保留 README 供查阅，不导入） |
| `四书五经/`、`论语/`、`蒙学/`、`幽梦影/` | 散文/蒙学/语录，非古诗词，避免混入正式题库 |

### 2.3 来源记录（poem_sources）写入规则

- `source_name = 'chinese-poetry'`
- `source_url = https://github.com/chinese-poetry/chinese-poetry/blob/<commit>/<urlencoded 文件路径>`（如 `.../blob/b8594f8.../全唐诗/poet.tang.0.json`；同时 manifest 保存 raw 地址）
- `source_type = 'github_dataset'`
- `source_version = <commit SHA>`（b8594f81a89752241442f2ce267d6f66f96704ee）
- `source_revision = NULL`（git 文件级修订见仓库历史）
- `license = 'MIT (repository) / upstream text licensing separate'`
- `base_edition`：诗经 `chapter·section`（如 `国风·周南`）、楚辞 `section`、唐诗三百首/宋词三百首 `tags`、其他可空
- `verification_status = 'UNVERIFIED'`，`verification_note = '来自 chinese-poetry 数据集整理，未经学术校勘核验'`
- `fetched_at = 下载时间`，`verified_at = NULL`

## 3. 来源二：中国哲学书电子化计划（ctext.org）— 仅作为核验参考

- 网站：https://ctext.org/ ；数字人文：https://ctext.org/digital-humanities ；API：https://ctext.org/tools/api
- 许可/条款：内容与 API 受 ctext 网站使用条款约束；其 API 有访问频率与用途限制，禁止未经许可的大规模爬取、批量复制全文或绕过访问限制。
- 本项目的用法：**不进行任何程序化抓取**。仅在文档层面作为出处核对的人工参考来源（用户在人工核验时可自行查询），不进入自动化管道。DATA_SOURCES 记录其存在与限制，符合"了解许可与使用条件后再决定用法"的要求。

## 4. 来源三：维基文库（Wikisource）— 可选抽样核验

- 网站：https://zh.wikisource.org/ ，官方 MediaWiki API：`https://zh.wikisource.org/w/api.php`
- 许可：各页面底本与许可不同（页脚/页面头部标注，如 PD-old、CC 等），按具体页面核查；记录页面标题、URL、revision id、底本说明。
- 本项目的用法：提供**可选脚本** `scripts/verify_with_wikisource.py`，仅对**少量抽样作品**（默认 ≤10 首，可配置；请求间隔 ≥1s，带说明性 User-Agent）通过 MediaWiki API（`action=query&prop=revisions&rvprop=ids|timestamp` 等）获取页面元数据，核对其正文包含关系后：
  - 追加一条 `poem_sources` 记录：`source_name='wikisource'`, `source_url='https://zh.wikisource.org/wiki/<页面名>'`, `source_type='mediawiki_api'`, `source_revision=<revid>`, `license='页面标注（按页面核查）'`, `base_edition=<页面标注>`, `verification_status='VERIFIED'`（或 `DISPUTED`/`REJECTED` 按核对结果）, `verification_note`, `verified_at=now`。
  - 不批量复制全文；仅对已入库的少量抽样作核验示范，展示 VERIFIED/DISPUTED/REJECTED 状态流转。默认关闭、需显式运行。

## 5. 数据采集工作流（脚本：backend/scripts/）

```
download_poetry.py      ① 下载原始数据（git sparse clone + manifest，原样保存）
import_poetry.py        ②③④ 解析作品字段、清洗、建 poems/poem_sources（幂等分批）
normalize_poems.py      ④ 生成 normalized_content（标点/空白规范化，不改汉字）
split_poem_lines.py     ⑤ 拆分诗句（original_text/normalized_text/match_text，保留顺序与标点）
build_keyword_index.py  ⑥ 令字索引（keywords + poem_line_keywords）
validate_poetry.py      ⑦ 数据质量检查（异常标记/清点，不删除原文）
generate_import_report.py ⑨ 导入报告（JSON + Markdown）
verify_with_wikisource.py （可选）维基文库抽样核验
```

- **① download_poetry.py**：使用 `git clone --depth 1 --filter=blob:none --sparse` 于 `data/raw/chinese-poetry/`，`git sparse-checkout set --no-cone` 只检出所需数据集文件（规避 GitHub API 60 次/小时限流与宋诗大文件）；记录 `git rev-parse HEAD` → `data/raw/manifest.json`（repo URL、commit、fetched_at、文件清单、大小）；LICENSE/README 保留在仓库内。支持重复执行（已存在则校验后跳过或 `--force` 重拉）。
- **② import_poetry.py**：`--dataset` 可选，逐文件读取解析（字段映射见 §2.1），content = `\n`.join(paragraphs)，`content_hash = sha256(content 统一 \n 后)`，按 `(title, author, content_hash)` 幂等插入 poems，poem_sources 按 `(poem_id, source_name, source_url)` 幂等插入；每文件一个事务批次（失败可从中断处继续）；每批次写 `import_runs`；同文本多来源合并为多 source 行；题同名近但文本不同的作品均导入（疑似重复组记入报告）。
- **④ normalize_poems.py**：对 `normalized_content` 为空的作品生成规范化正文：统一全半角标点与空白，换行保留为段落分隔；**不改动任何汉字**，不修改原始 `content`。可重复执行（只处理为空的）。
- **⑤ split_poem_lines.py**：按句读标点（`，。！？；：、,.;!?:\n` 等）拆句；每条 `original_text` 为该句原文（保留句末标点），`normalized_text`、`match_text`（仅汉字）；`line_index` 从 0 递增；已有诗句的作品跳过（幂等）。无汉字或不可拆分的作品标记 anomaly 且不产生诗句。
- **⑥ build_keyword_index.py**：统计每条诗句的去重汉字 → upsert keywords（character, line_count）；生成 `poem_line_keywords`（`INSERT OR IGNORE`）；`is_playable = line_count >= 20`（环境变量 `KEYWORD_PLAYABLE_MIN_LINES` 可配）。批量 executemany、分批提交，重复执行结果一致（先清空重建或增量 upsert，见脚本实现）。
- **⑦ validate_poetry.py**：检查空作品/空作者/异常字符（非汉字异常符号）/重复记录（同 hash、同题近文疑似重复组）/不可拆/超短超长句；输出问题清单 JSON；异常记录保留在库中并以 `quality_flag='ANOMALY'`+`quality_note` 标记。
- **⑨ generate_import_report.py**：汇总 DB 与 import_runs/manifest → `data/reports/import_report_<timestamp>.{json,md}`：数据来源、版本、获取时间、原始文件数、原始作品数、清洗后作品数、诗句总数、作者数、各朝代/文体作品数、重复记录数、异常数、待核验数（UNVERIFIED 计数）、失败数。

## 6. 合规检查清单

- [x] 阅读 chinese-poetry README/LICENSE 并记录版本、许可、数据特征（繁体/简体、已知错误自述）
- [x] 原始文件保留不修改，manifest 可追溯（commit + URL + 时间）
- [x] 未使用任何 AI 生成内容；未编造作者/朝代/出处
- [x] 不抓取 ctext.org；只在文档说明其条款限制
- [x] 维基文库仅通过官方 MediaWiki API 限量抽样核验，保留页面标题/URL/revision id/许可说明
- [x] 来源许可与核验状态分开存储（poem_sources.license / verification_status / verification_note）
- [x] 所有 chinese-poetry 记录默认 UNVERIFIED；不宣称权威校勘
