"""生成 poems.normalized_content（规范化空白与标点，绝不改动汉字与原始 content）。

用法：
    python scripts/normalize_poems.py [--all]

幂等：默认只处理 normalized_content 为空且 content 非空的作品。
"""
import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.utils.text_norm import normalize_text
from scripts._common import connect_sqlite, get_app


def main() -> None:
    parser = argparse.ArgumentParser(description="规范化作品正文")
    parser.add_argument("--all", action="store_true", help="重算所有作品的 normalized_content")
    args = parser.parse_args()

    app = get_app()
    conn = connect_sqlite(app)
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    cur = conn.cursor()

    if args.all:
        rows = cur.execute("SELECT id, content FROM poems WHERE content != ''").fetchall()
    else:
        rows = cur.execute(
            "SELECT id, content FROM poems WHERE normalized_content = '' AND content != ''"
        ).fetchall()

    updates = [(normalize_text(content, keep_newlines=True), pid) for pid, content in rows]
    for i in range(0, len(updates), 2000):
        cur.executemany("UPDATE poems SET normalized_content = ? WHERE id = ?", updates[i:i + 2000])
        conn.commit()

    print(f"[normalize] 更新 normalized_content: {len(updates)} 条")
    conn.close()


if __name__ == "__main__":
    main()
