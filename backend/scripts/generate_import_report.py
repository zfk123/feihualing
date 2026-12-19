"""生成导入报告（JSON 与 Markdown）：data/reports/import_report_<ts>.json / .md

用法：
    python scripts/generate_import_report.py
"""
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts._common import (
    POETRY1_MANIFEST_PATH,
    PROCESSED_DIR,
    REPORTS_DIR,
    connect_sqlite,
    get_app,
    load_manifest,
    now_utc_naive,
)


def _load_poetry1_manifest() -> dict:
    if not POETRY1_MANIFEST_PATH.exists():
        return {}
    try:
        return json.loads(POETRY1_MANIFEST_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def collect_report(app, conn) -> dict:
    cur = conn.cursor()
    manifest = load_manifest() or {}
    poetry1_manifest = _load_poetry1_manifest()

    runs = {}
    for (rid, dataset, version, status, started, finished, stats_json) in cur.execute(
        "SELECT id, dataset, source_version, status, started_at, finished_at, stats_json "
        "FROM import_runs ORDER BY id"
    ):
        stats = {}
        if stats_json:
            try:
                stats = json.loads(stats_json)
            except json.JSONDecodeError:
                stats = {}
        runs.setdefault(dataset, []).append({
            "id": rid, "dataset": dataset, "source_version": version, "status": status,
            "started_at": started, "finished_at": finished, "stats": stats,
        })

    dataset_rows = []
    raw_records_total = 0
    duplicates_total = 0
    failures_total = 0
    failed_runs = 0
    malformed_total = 0
    for dataset, items in runs.items():
        done = [r for r in items if r["status"] == "DONE"]
        primary = next((r for r in done if r["stats"].get("inserted_poems", 0) > 0), None) or (done[0] if done else None)
        failed_runs += sum(1 for r in items if r["status"] == "FAILED")
        stats = primary["stats"] if primary else {}
        raw_records_total += stats.get("raw_records", 0)
        duplicates_total += stats.get("duplicate_records", 0)
        failures_total += stats.get("failures", 0)
        malformed_total += stats.get("skipped_malformed", 0)
        dataset_rows.append({
            "dataset": dataset,
            "dataset_key": stats.get("dataset_key"),
            "status": primary["status"] if primary else "NOT_RUN",
            "raw_files": stats.get("raw_files", 0),
            "raw_records": stats.get("raw_records", 0),
            "inserted_poems": stats.get("inserted_poems", 0),
            "existing_poems": stats.get("existing_poems", 0),
            "duplicate_records": stats.get("duplicate_records", 0),
            "skipped_malformed": stats.get("skipped_malformed", 0),
            "anomalies": stats.get("anomalies", 0),
            "sources_inserted": stats.get("sources_inserted", 0),
            "failures": stats.get("failures", 0),
            "reruns": max(len(items) - 1, 0),
        })

    def rows(sql):
        return cur.execute(sql).fetchall()

    poems_total = cur.execute("SELECT COUNT(*) FROM poems").fetchone()[0]
    lines_total = cur.execute("SELECT COUNT(*) FROM poem_lines").fetchone()[0]
    authors_total = cur.execute("SELECT COUNT(DISTINCT author) FROM poems").fetchone()[0]
    dynasty_dist = [{"dynasty": d or "(空)", "count": c} for d, c in rows(
        "SELECT dynasty, COUNT(*) c FROM poems GROUP BY dynasty ORDER BY c DESC")]
    genre_dist = [{"genre": g or "(空)", "count": c} for g, c in rows(
        "SELECT genre, COUNT(*) c FROM poems GROUP BY genre ORDER BY c DESC")]
    anomaly_by_note = [{"note": n or "(无说明)", "count": c} for n, c in rows(
        "SELECT quality_note, COUNT(*) c FROM poems WHERE quality_flag = 'ANOMALY' "
        "GROUP BY quality_note ORDER BY c DESC")]
    anomaly_total = sum(x["count"] for x in anomaly_by_note)
    verification = {s: c for s, c in rows(
        "SELECT verification_status, COUNT(*) FROM poem_sources GROUP BY verification_status")}
    sources_total = cur.execute("SELECT COUNT(*) FROM poem_sources").fetchone()[0]
    unverified_total = verification.get("UNVERIFIED", 0)
    dup_title_groups = cur.execute(
        "SELECT COUNT(*) FROM (SELECT title, author FROM poems GROUP BY title, author HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    dup_hash_groups = cur.execute(
        "SELECT COUNT(*) FROM (SELECT content_hash FROM poems GROUP BY content_hash HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    poems_with_lines = cur.execute(
        "SELECT COUNT(*) FROM poems p WHERE EXISTS (SELECT 1 FROM poem_lines l WHERE l.poem_id = p.id)"
    ).fetchone()[0]

    keyword_report = None
    kw_path = PROCESSED_DIR / "keyword_index_report.json"
    if kw_path.exists():
        try:
            keyword_report = json.loads(kw_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            keyword_report = None

    validation_summary = None
    val_reports = sorted(REPORTS_DIR.glob("validation_report_*.json"))
    if val_reports:
        try:
            v = json.loads(val_reports[-1].read_text(encoding="utf-8"))
            validation_summary = {
                "report_file": val_reports[-1].name,
                "generated_at": v.get("generated_at"),
                "poems_without_lines": v.get("poems_without_lines"),
                "lines_non_hanzi_or_empty": v.get("lines_non_hanzi_or_empty"),
                "line_length": v.get("line_length"),
                "duplicate_title_author_groups": v.get("duplicate_title_author_groups"),
            }
        except (json.JSONDecodeError, OSError):
            validation_summary = None

    data_source = {
        "source_name": manifest.get("source_name", "chinese-poetry"),
        "repo_url": manifest.get("repo_url"),
        "commit": manifest.get("commit"),
        "fetched_at": manifest.get("fetched_at"),
        "license": manifest.get("license"),
        "raw_file_count": manifest.get("file_count", 0),
    }
    data_sources = [data_source]
    if poetry1_manifest:
        data_sources.append({
            "source_name": poetry1_manifest.get("source_name", "Poetry-1"),
            "repo_url": poetry1_manifest.get("repo_url"),
            "commit": poetry1_manifest.get("commit"),
            "fetched_at": poetry1_manifest.get("fetched_at"),
            "license": poetry1_manifest.get("license"),
            "raw_file_count": poetry1_manifest.get("file_count", 0),
        })
    raw_files_count = manifest.get("file_count", 0) + poetry1_manifest.get("file_count", 0)

    return {
        "generated_at": now_utc_naive().isoformat(timespec="seconds"),
        "data_source": data_source,
        "data_sources": data_sources,
        "raw_files_count": raw_files_count,
        "raw_records_total": raw_records_total,
        "skipped_malformed_total": malformed_total,
        "excluded_files": manifest.get("excluded", []),
        "cleaned": {
            "poems_total": poems_total,
            "poems_with_lines": poems_with_lines,
            "anomaly_total": anomaly_total,
        },
        "lines_total": lines_total,
        "authors_total": authors_total,
        "dynasty_distribution": dynasty_dist,
        "genre_distribution": genre_dist,
        "duplicates": {
            "records_skipped": duplicates_total,
            "title_author_groups": dup_title_groups,
            "exact_content_groups": dup_hash_groups,
        },
        "anomalies": {"total": anomaly_total, "by_note": anomaly_by_note},
        "verification": {
            "sources_total": sources_total,
            "by_status": verification,
            "pending_verification": unverified_total,
        },
        "import_failures": failures_total + failed_runs,
        "datasets": dataset_rows,
        "keyword_index": keyword_report,
        "validation": validation_summary,
    }


def render_markdown(report: dict) -> str:
    lines = []
    lines.append("# 诗词数据导入报告")
    lines.append("")
    lines.append(f"- 生成时间：{report['generated_at']}")
    sources = report.get("data_sources") or [report["data_source"]]
    for idx, src in enumerate(sources, start=1):
        prefix = "数据来源" if len(sources) == 1 else f"数据来源 {idx}"
        lines.append(f"- {prefix}：{src.get('source_name')}（{src.get('repo_url')}）")
        lines.append(f"- 数据版本（commit {idx}）：`{src.get('commit')}`")
        lines.append(f"- 数据获取时间（{idx}）：{src.get('fetched_at')}")
        lines.append(f"- 来源许可（{idx}）：{src.get('license')}（仅覆盖仓库整理成果，不覆盖上游文本）")
    lines.append("")
    cleaned = report["cleaned"]
    lines.append("## 汇总")
    lines.append("")
    lines.append("| 项目 | 数值 |")
    lines.append("|---|---|")
    lines.append(f"| 原始文件数量 | {report['raw_files_count']} |")
    lines.append(f"| 原始作品数量（记录数） | {report['raw_records_total']} |")
    lines.append(f"| 上游损坏跳过行数 | {report.get('skipped_malformed_total', 0)} |")
    lines.append(f"| 清洗后作品数量 | {cleaned['poems_total']} |")
    lines.append(f"| 含诗句作品数量 | {cleaned['poems_with_lines']} |")
    lines.append(f"| 诗句总数量 | {report['lines_total']} |")
    lines.append(f"| 作者数量 | {report['authors_total']} |")
    lines.append(f"| 重复记录数量（导入跳过） | {report['duplicates']['records_skipped']} |")
    lines.append(f"| 同题同作者多版本组 | {report['duplicates']['title_author_groups']} |")
    lines.append(f"| 同文不同出处组 | {report['duplicates']['exact_content_groups']} |")
    lines.append(f"| 异常记录数量 | {report['anomalies']['total']} |")
    lines.append(f"| 待核验数量（UNVERIFIED 来源记录） | {report['verification']['pending_verification']} |")
    lines.append(f"| 导入失败数量 | {report['import_failures']} |")
    lines.append("")
    lines.append("## 各数据集明细")
    lines.append("")
    lines.append("| 数据集 | 状态 | 文件 | 原始记录 | 新增作品 | 已存在 | 重复 | 损坏跳过 | 异常 | 来源记录 | 失败 | 重跑次数 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for d in report["datasets"]:
        lines.append(
            f"| {d['dataset']} | {d['status']} | {d['raw_files']} | {d['raw_records']} | "
            f"{d['inserted_poems']} | {d['existing_poems']} | {d['duplicate_records']} | "
            f"{d.get('skipped_malformed', 0)} | {d['anomalies']} | {d['sources_inserted']} | "
            f"{d['failures']} | {d['reruns']} |"
        )
    lines.append("")
    lines.append("## 各朝代作品数量")
    lines.append("")
    lines.append("| 朝代 | 数量 |")
    lines.append("|---|---|")
    for row in report["dynasty_distribution"]:
        lines.append(f"| {row['dynasty']} | {row['count']} |")
    lines.append("")
    lines.append("## 各文体作品数量")
    lines.append("")
    lines.append("| 文体 | 数量 |")
    lines.append("|---|---|")
    for row in report["genre_distribution"]:
        lines.append(f"| {row['genre']} | {row['count']} |")
    lines.append("")
    lines.append("## 异常记录分布（已标记保留，未删除、未擅改）")
    lines.append("")
    lines.append("| 异常说明 | 数量 |")
    lines.append("|---|---|")
    for row in report["anomalies"]["by_note"]:
        lines.append(f"| {row['note']} | {row['count']} |")
    lines.append("")
    lines.append("## 来源核验状态")
    lines.append("")
    lines.append("| 状态 | 来源记录数 |")
    lines.append("|---|---|")
    for status, count in sorted(report["verification"]["by_status"].items()):
        lines.append(f"| {status} | {count} |")
    lines.append("")
    if report["keyword_index"]:
        kw = report["keyword_index"]
        lines.append("## 令字索引")
        lines.append("")
        lines.append(f"- 汉字总数：{kw.get('keywords_total')}")
        lines.append(f"- 可玩令字（出现 >= {kw.get('min_lines')} 条诗句）：{kw.get('keywords_playable')}")
        lines.append(f"- 诗句↔汉字关联：{kw.get('links_total')}")
        lines.append("")
    if report["excluded_files"]:
        lines.append("## 排除的文件")
        lines.append("")
        for item in report["excluded_files"]:
            lines.append(f"- `{item['path']}`：{item['reason']}")
        lines.append("")
    if report["validation"]:
        v = report["validation"]
        lines.append("## 最近一次质量检查摘要")
        lines.append("")
        lines.append(f"- 报告：`{v.get('report_file')}`（{v.get('generated_at')}）")
        lines.append(f"- 有正文但无诗句的作品：{v.get('poems_without_lines')}")
        lines.append(f"- 非汉字/空 match_text 诗句：{v.get('lines_non_hanzi_or_empty')}")
        lines.append(f"- 同题同作者多版本组：{v.get('duplicate_title_author_groups')}")
        ll = v.get("line_length") or {}
        lines.append(
            f"- 诗句长度：min={ll.get('min')} max={ll.get('max')} avg={ll.get('avg')} "
            f"<2 字={ll.get('shorter_than_2')} >30 字={ll.get('longer_than_30')}"
        )
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    app = get_app()
    conn = connect_sqlite(app)
    report = collect_report(app, conn)
    conn.close()

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = now_utc_naive().strftime("%Y%m%d_%H%M%S")
    json_path = REPORTS_DIR / f"import_report_{ts}.json"
    md_path = REPORTS_DIR / f"import_report_{ts}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    print(f"[report] JSON -> {json_path}")
    print(f"[report] Markdown -> {md_path}")
    print(
        f"[report] 原始记录 {report['raw_records_total']}，作品 {report['cleaned']['poems_total']}，"
        f"诗句 {report['lines_total']}，作者 {report['authors_total']}，"
        f"异常 {report['anomalies']['total']}，失败 {report['import_failures']}"
    )


if __name__ == "__main__":
    main()
