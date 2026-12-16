"""建立令字索引：keywords（全部汉字统计）+ poem_line_keywords（诗句↔汉字多对多）。

用法：
    python scripts/build_keyword_index.py

is_playable = line_count >= KEYWORD_PLAYABLE_MIN_LINES（默认 20）。
全量重建，重复执行结果一致。
"""
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts._common import PROCESSED_DIR, connect_sqlite, get_app

LINK_BATCH = 50000


def main() -> None:
    started = time.time()
    app = get_app()
    min_lines = int(app.config["KEYWORD_PLAYABLE_MIN_LINES"])
    conn = connect_sqlite(app)
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-131072")
    rcur = conn.cursor()
    wcur = conn.cursor()

    wcur.execute("DELETE FROM poem_line_keywords")
    wcur.execute("DELETE FROM keywords")
    conn.commit()

    # 第一遍：统计每个汉字出现在多少条诗句中（每条诗句内去重）
    counts = {}
    rcur.execute("SELECT match_text FROM poem_lines")
    while True:
        chunk = rcur.fetchmany(10000)
        if not chunk:
            break
        for (match_text,) in chunk:
            for ch in set(match_text or ""):
                counts[ch] = counts.get(ch, 0) + 1

    chars = sorted(counts)
    wcur.executemany(
        "INSERT INTO keywords (character, line_count, is_playable) VALUES (?,?,?)",
        [(ch, counts[ch], 1 if counts[ch] >= min_lines else 0) for ch in chars],
    )
    conn.commit()

    kw_map = {ch: kid for kid, ch in wcur.execute("SELECT id, character FROM keywords")}

    # 第二遍：写入诗句↔令字关联
    links = 0
    pending = []
    rcur.execute("SELECT id, match_text FROM poem_lines ORDER BY id")
    while True:
        chunk = rcur.fetchmany(10000)
        if not chunk:
            break
        for line_id, match_text in chunk:
            for ch in set(match_text or ""):
                pending.append((line_id, kw_map[ch]))
            if len(pending) >= LINK_BATCH:
                wcur.executemany(
                    "INSERT OR IGNORE INTO poem_line_keywords (poem_line_id, keyword_id) VALUES (?,?)",
                    pending,
                )
                links += len(pending)
                pending.clear()
                conn.commit()
    if pending:
        wcur.executemany(
            "INSERT OR IGNORE INTO poem_line_keywords (poem_line_id, keyword_id) VALUES (?,?)",
            pending,
        )
        links += len(pending)
        conn.commit()

    playable = sum(1 for ch in chars if counts[ch] >= min_lines)
    stats = {
        "min_lines": min_lines,
        "keywords_total": len(chars),
        "keywords_playable": playable,
        "links_total": links,
        "elapsed_seconds": round(time.time() - started, 2),
    }
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    (PROCESSED_DIR / "keyword_index_report.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"[keywords] 汉字 {stats['keywords_total']}，可玩令字 {playable}（>={min_lines} 句），"
        f"关联 {links} 条（{stats['elapsed_seconds']}s）"
    )
    conn.close()


if __name__ == "__main__":
    main()
