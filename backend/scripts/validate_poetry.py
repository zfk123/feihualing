"""数据质量检查：统计与异常清点，输出 validation_report_<ts>.json。只读检查，不删除/修改数据。

用法：
    python scripts/validate_poetry.py
"""
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.utils.text_norm import is_hanzi
from scripts._common import REPORTS_DIR, connect_sqlite, get_app, now_utc_naive


def main() -> None:
    app = get_app()
    conn = connect_sqlite(app)
    cur = conn.cursor()
    report = {"generated_at": now_utc_naive().isoformat(timespec="seconds")}

    def scalar(sql, params=()):
        row = cur.execute(sql, params).fetchone()
        return row[0] if row and row[0] is not None else 0

    report["poems_total"] = scalar("SELECT COUNT(*) FROM poems")
    report["poems_empty_content"] = scalar("SELECT COUNT(*) FROM poems WHERE content = ''")
    report["poems_without_lines"] = scalar(
        "SELECT COUNT(*) FROM poems p WHERE p.content != '' "
        "AND NOT EXISTS (SELECT 1 FROM poem_lines l WHERE l.poem_id = p.id)"
    )
    report["authors_total"] = scalar("SELECT COUNT(DISTINCT author) FROM poems")
    report["authors_anonymous"] = scalar("SELECT COUNT(*) FROM poems WHERE author = '佚名'")

    # 异常/待核验记录（保留标记）
    anomaly_rows = cur.execute(
        "SELECT quality_note, COUNT(*) FROM poems WHERE quality_flag = 'ANOMALY' "
        "GROUP BY quality_note ORDER BY COUNT(*) DESC"
    ).fetchall()
    report["anomaly_total"] = sum(c for _, c in anomaly_rows)
    report["anomaly_by_note"] = [{"note": n or "(无说明)", "count": c} for n, c in anomaly_rows]

    # 疑似重复组（同题同名多版本）与精确同文
    dup_hash = cur.execute(
        "SELECT COUNT(*) FROM (SELECT content_hash FROM poems GROUP BY content_hash HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    dup_title = cur.execute(
        "SELECT COUNT(*) FROM (SELECT title, author FROM poems GROUP BY title, author HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    report["duplicate_exact_groups"] = dup_hash
    report["duplicate_title_author_groups"] = dup_title
    report["duplicate_title_author_samples"] = [
        {"title": t, "author": a, "count": c}
        for t, a, c in cur.execute(
            "SELECT title, author, COUNT(*) c FROM poems GROUP BY title, author HAVING c > 1 "
            "ORDER BY c DESC LIMIT 10"
        )
    ]

    # 诗句文本检查
    report["lines_total"] = scalar("SELECT COUNT(*) FROM poem_lines")
    bad_match = []
    bad_count = 0
    short_count = 0
    long_count = 0
    min_len = None
    max_len = 0
    total_len = 0
    cur.execute("SELECT id, match_text FROM poem_lines")
    while True:
        chunk = cur.fetchmany(20000)
        if not chunk:
            break
        for line_id, match_text in chunk:
            if not match_text:
                bad_count += 1
                if len(bad_match) < 10:
                    bad_match.append({"line_id": line_id, "match_text": match_text})
                continue
            if any(not is_hanzi(ch) for ch in match_text):
                bad_count += 1
                if len(bad_match) < 10:
                    bad_match.append({"line_id": line_id, "match_text": match_text})
            n = len(match_text)
            total_len += n
            if min_len is None or n < min_len:
                min_len = n
            if n > max_len:
                max_len = n
            if n < 2:
                short_count += 1
            if n > 30:
                long_count += 1
    lines_total = report["lines_total"]
    report["lines_non_hanzi_or_empty"] = bad_count
    report["lines_non_hanzi_samples"] = bad_match
    report["line_length"] = {
        "min": min_len or 0, "max": max_len,
        "avg": round(total_len / lines_total, 2) if lines_total else 0,
        "shorter_than_2": short_count, "longer_than_30": long_count,
    }

    # 令字索引状态
    report["keywords_total"] = scalar("SELECT COUNT(*) FROM keywords")
    report["keywords_playable"] = scalar("SELECT COUNT(*) FROM keywords WHERE is_playable = 1")
    report["poem_line_keywords_total"] = scalar("SELECT COUNT(*) FROM poem_line_keywords")

    # 来源核验状态
    report["source_verification"] = {
        status: count
        for status, count in cur.execute(
            "SELECT verification_status, COUNT(*) FROM poem_sources GROUP BY verification_status"
        )
    }
    report["sources_total"] = scalar("SELECT COUNT(*) FROM poem_sources")
    report["poems_with_verified_source"] = scalar(
        "SELECT COUNT(DISTINCT poem_id) FROM poem_sources WHERE verification_status = 'VERIFIED'"
    )

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = now_utc_naive().strftime("%Y%m%d_%H%M%S")
    out_path = REPORTS_DIR / f"validation_report_{ts}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_keys = [
        "poems_total", "poems_empty_content", "poems_without_lines", "anomaly_total",
        "lines_total", "lines_non_hanzi_or_empty", "authors_total", "keywords_total",
        "keywords_playable", "poem_line_keywords_total", "duplicate_exact_groups",
        "duplicate_title_author_groups", "sources_total",
    ]
    print("[validate] 摘要:")
    for k in summary_keys:
        print(f"  {k}: {report[k]}")
    print(f"  line_length: {report['line_length']}")
    print(f"  source_verification: {report['source_verification']}")
    print(f"[validate] 报告 -> {out_path}")
    conn.close()


if __name__ == "__main__":
    main()
