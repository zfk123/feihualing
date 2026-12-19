"""将作品正文拆分为诗句（poem_lines）：保留顺序与原始标点，生成 match_text。

用法：
    python scripts/split_poem_lines.py

幂等：仅处理尚无诗句的作品；无法拆分（无汉字/无标点片段全空）的作品标记
quality_flag=ANOMALY 且注明原因，不删除、不擅改原文。
"""
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.utils.text_norm import split_poem_content
from scripts._common import connect_sqlite, get_app

BATCH_SIZE = 10000


def main() -> None:
    started = time.time()
    app = get_app()
    conn = connect_sqlite(app)
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-131072")
    cur = conn.cursor()

    rows = cur.execute(
        "SELECT p.id, p.content FROM poems p WHERE p.content != '' "
        "AND NOT EXISTS (SELECT 1 FROM poem_lines l WHERE l.poem_id = p.id) ORDER BY p.id"
    ).fetchall()

    pending = []
    lines_total = 0
    poems_processed = 0
    poems_flagged = 0

    def flush() -> None:
        nonlocal lines_total
        if pending:
            cur.executemany(
                "INSERT OR IGNORE INTO poem_lines "
                "(poem_id, line_index, original_text, normalized_text, match_text) VALUES (?,?,?,?,?)",
                pending,
            )
            lines_total += len(pending)
            pending.clear()
            conn.commit()

    for pid, content in rows:
        segments = split_poem_content(content)
        if not segments:
            cur.execute(
                "UPDATE poems SET quality_flag = 'ANOMALY', "
                "quality_note = CASE "
                "WHEN quality_note IS NULL OR quality_note = '' THEN ? "
                "WHEN instr(quality_note, ?) > 0 THEN quality_note "
                "ELSE quality_note || '; ' || ? END WHERE id = ?",
                ("无法拆分诗句", "无法拆分诗句", "无法拆分诗句", pid),
            )
            conn.commit()
            poems_flagged += 1
            continue
        poems_processed += 1
        for idx, seg in enumerate(segments):
            pending.append((pid, idx, seg["original_text"], seg["normalized_text"], seg["match_text"]))
        if len(pending) >= BATCH_SIZE:
            flush()

    flush()
    print(
        f"[split] 处理作品 {poems_processed}，生成诗句 {lines_total}，"
        f"标记无法拆分 {poems_flagged}（{round(time.time() - started, 2)}s）"
    )
    conn.close()


if __name__ == "__main__":
    main()
