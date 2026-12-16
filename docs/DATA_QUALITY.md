# 数据质量说明（DATA_QUALITY）

本文件记录诗词数据集的清洗规则、质量检查结果、已知数据特征与处理策略。
对应导入批次来源：chinese-poetry @ `b8594f81a89752241442f2ce267d6f66f96704ee`（获取于 2026-12-16）。
报告位于 `backend/data/reports/`（`import_report_*.json/.md`、`validation_report_*.json`）。

## 1. 数据总览（本次导入实测）

| 指标 | 数值 |
|---|---|
| 原始文件数 | 99（全唐诗 58 + 唐诗三百首 1 + 全宋词 23 + 宋词三百首 1 + 花间集 10 + 南唐 1 + 元曲 1 + 诗经 1 + 楚辞 1 + 曹操 1 + 纳兰 1） |
| 原始作品记录数 | 91,559 |
| 导入跳过/合并的重复记录 | 557（同 `title+author+content_hash`） |
| 入库作品数（poems） | 91,002 |
| 来源记录数（poem_sources） | 91,546（同一作品多来源时保留多条，如 543 部作品有 ≥2 条来源） |
| 拆分诗句数（poem_lines） | 974,405（来自 90,679 部作品） |
| 作者数 | 5,403 |
| 汉字总数 / 可玩令字（≥20 句） | 11,693 / 6,191 |
| 诗句↔汉字关联（poem_line_keywords） | 5,314,770 |

朝代分布：唐 57,615；宋 21,142；元 11,049；五代 542；先秦 370；清 258；汉 26。
文体分布：诗 57,668；词 21,915；曲 11,049；诗经 305；楚辞 65。

## 2. 已知数据特征（如实保留，不做擅改）

1. **繁简混存**：`全唐诗`（含 `唐诗三百首`）为繁体字（数据集 README 明示）；`宋词`、`元曲`、`诗经`、`楚辞`、`花间集`、`纳兰性德` 等为简体字。按任务书"不得擅自修改原始诗词文本、不允许修改汉字"，本系统**不做繁简转换**，原样入库、原样精确匹配。已知差异示例：《全唐诗·静夜思》为"牀前看月光……舉頭望山月"（全唐诗版本），与现代流行版"床前明月光……"不同——此为原始版本差异，不修正。
2. **同文多来源**：如苏轼《水调歌头》（"明月几时有，把酒问青天"）同时存在于 `宋词/ci.song.1000.json` 与 `宋词三百首.json`，合并为 1 部作品 + 2 条 `poem_sources`，不丢出处。
3. **同题多版本**：`唐诗三百首` 与 `全唐诗` 大部分文本一致（354 条合并去重），12 条文本有差异的作为独立作品保留；`元曲`、`全唐诗`、`全宋词` 内部存在少量完全重复记录（4/4/8 条）已合并。按 (title, author) 聚合的"疑似重复组"共 4,795 组（含同词牌不同作品、同题异文等正常情况与需人工核验的异文）；按 content_hash 的同文不同题组 760 组。
4. **词牌名作为题目**：宋词无独立题目，`title` 取词牌名（`rhythmic`）；同名同作者多首词以不同正文区分。
5. **元曲 dynasty 字段**：原始数据为 `yuan`，映射为中文"元"。
6. **纳兰性德诗集**：原始字段名为 `para`；231 首标题含"·"记为词（genre=词），其余 27 首记为诗。
7. **花间集序**（`huajianji-0-preface.json`）为散文，非诗词内容，导入时排除并在 manifest/报告中记录原因。

## 3. 清洗与异常处理规则

- **不删除、不擅改原文**：一切可疑记录保留在 `poems` 中，标记 `quality_flag='ANOMALY'` 与 `quality_note`，并排除在可匹配诗句（`poem_lines`）之外。
- **内容一致性**：`content` 为原始段落以 `\n` 连接（仅去除段落首尾空白）；`content_hash=sha256(换行统一后的 content)` 用于幂等去重；`normalized_content` 仅规范空白与标点（全半角、英文标点→中文标点），永不改动汉字。
- **诗句拆分**：按句读标点（`，。！？；：、,.;!?:!?…` 与换行）拆句；`original_text` 保留句末标点原文；`match_text` 仅保留汉字（CJK 基本区 + 扩展 A 区）；纯标点片段丢弃。
- **异常标记统计（共 337 部，占 0.37%）**：
  - `原文为空`：147 部（元曲 143、全唐诗 4）——无正文，无可匹配诗句；
  - `标题为空`：14 部（全唐诗）——保留为"无题"并标记；
  - `标题为空; 无法拆分诗句`：154 部（全唐诗，标题与内容均不可用的残片）；
  - `无法拆分诗句`：22 部——有正文但拆不出任何含汉字诗句；
  - 合计 337 部标为 ANOMALY，不参与游戏匹配，但保留原始记录。
- **`poems_without_lines`**：176 部（即有正文但无法拆分，均已被 ANOMALY 标记；其中 154 部同时标题为空）。
- **完整性检查**（validate_poetry.py）：`match_text` 非汉字/为空 = 0 条；诗句长度 min=1 / max=123 / avg=5.53；<2 字 3,900 条（多为"兮""之"类真实文本残留，如楚辞/元曲），>30 字 173 条（长句原文片段）——均为真实原文形态，不做裁剪。

## 4. 来源核验状态

- 全部 chinese-poetry 来源记录（91,546 条）`verification_status='UNVERIFIED'`：
  - 原因：仓库 MIT 许可仅覆盖其整理成果，README 自述"数据来源于互联网"，全唐诗 README 亦自述"目前此诗集还有大量错误需要更改"；
  - `license` 字段记录为 `MIT (repository) / upstream text licensing separate`，与核验状态分开存储。
- 维基文库抽样核验（`scripts/verify_with_wikisource.py`，可选、低频、少量）：
  - 运行结果见下节"核验记录"；核验通过 → 追加 `wikisource` 来源行并置 `VERIFIED`，不一致 → `DISPUTED` 并注明；`verified_at` 记录核验时间。
  - 仅作抽样示范，不宣称全库已经学术校勘。

### 核验记录

2026-12-16 通过 `scripts/verify_with_wikisource.py`（MediaWiki API，低频 2.5s 间隔、429 退避重试）对 `唐诗三百首` 抽样 10 部作品核验，结果写入 `poem_sources`（source_name='wikisource'，含页面标题/URL/revision id/核验说明/verified_at）：

| 结果 | 数量 | 说明 |
|---|---|---|
| VERIFIED | 4 | 维基文库页面正文包含作品首句，如《關山月》李白（御定全唐詩 卷018，revid=666172）、《望嶽》杜甫（revid=12919744）、《登樓》朱斌（revid=1983939）、《橫吹曲辭 出塞 一》王昌齡（revid=2344736） |
| DISPUTED | 6 | 页面未匹配到首句（多为异文/不同底本或检索到合集页），如《佳人》《月夜》《蟬》等——已标记争议/待人工复核，不删除 |

核验后的状态分布：UNVERIFIED 91,546 条（chinese-poetry 原始来源）、VERIFIED 4 条、DISPUTED 6 条（wikisource 抽样来源行）。
作品详情的聚合状态按"任一来源 VERIFIED → VERIFIED；否则任一 DISPUTED → DISPUTED；否则 UNVERIFIED"计算。

## 5. 重复执行的幂等性

- `import_poetry.py`：再次执行时全部记录命中 `(title, author, content_hash)` 唯一键 → `existing_poems` 计数、`inserted_poems=0`、`sources_inserted=0`；每批次写入 `import_runs` 可追溯。
- `normalize_poems.py`：默认仅处理 `normalized_content=''` 的记录；`split_poem_lines.py`：仅处理尚无诗句的作品。
- `build_keyword_index.py`：全量重建 keywords/关联表，重复执行结果完全一致。
- `generate_import_report.py`：每次生成带时间戳的 JSON + Markdown 报告；`import_runs` 保留历史批次。

## 6. 质量检查命令

```bash
cd backend
.venv/Scripts/python.exe scripts/validate_poetry.py        # 只读检查，输出 validation_report_*.json
.venv/Scripts/python.exe scripts/generate_import_report.py # 输出 import_report_*.json/.md
```
