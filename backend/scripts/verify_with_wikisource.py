"""（可选）维基文库抽样核验：通过官方 MediaWiki API 获取页面元数据与正文，
核对是否包含作品首句，并追加 wikisource 来源记录（VERIFIED / DISPUTED）。

用法：
    python scripts/verify_with_wikisource.py [--limit 8] [--dataset 唐诗三百首]

注意：遵守维基文库使用条款——低频（默认每次请求间隔 1.5s）、少量抽样（默认 ≤8 首）、
带说明性 User-Agent、不批量复制全文；核验结果仅为抽样参考，不改变原始作品文本。
"""
import argparse
import sys
import time
from pathlib import Path
from urllib.parse import quote

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import requests  # noqa: E402

from app.utils.text_norm import extract_hanzi  # noqa: E402
from scripts._common import connect_sqlite, fmt_dt, get_app, now_utc_naive  # noqa: E402

API_URL = "https://zh.wikisource.org/w/api.php"
USER_AGENT = "feihualing-poetry-verifier/1.0 (educational project; low-volume sampling)"
REQUEST_INTERVAL = 2.5  # 秒：对同一 API 的请求间隔，遵守站点限流


def api_get(params: dict, timeout: int = 25, retries: int = 2) -> dict:
    last_exc = None
    for attempt in range(retries + 1):
        try:
            resp = requests.get(
                API_URL,
                params={**params, "format": "json"},
                headers={"User-Agent": USER_AGENT},
                timeout=timeout,
            )
            if resp.status_code == 429:
                wait = float(resp.headers.get("Retry-After") or 8)
                time.sleep(min(wait, 30))
                last_exc = requests.HTTPError("429 Too Many Requests", response=resp)
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(3 * (attempt + 1))
    raise last_exc


def search_page(term: str):
    data = api_get({"action": "query", "list": "search", "srsearch": term, "srlimit": 1})
    hits = data.get("query", {}).get("search", [])
    return hits[0]["title"] if hits else None


def fetch_page(title: str):
    data = api_get({
        "action": "query", "prop": "revisions", "rvprop": "ids|timestamp|content",
        "rvslots": "main", "titles": title, "redirects": 1, "formatversion": 2,
    })
    pages = data.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        return None
    page = pages[0]
    revs = page.get("revisions") or []
    if not revs:
        return None
    rev = revs[0]
    content = ((rev.get("slots") or {}).get("main") or {}).get("content") or ""
    return {
        "page_title": page.get("title") or title,
        "revid": rev.get("revid"),
        "timestamp": rev.get("timestamp"),
        "content": content,
    }


def upsert_source(cur, poster, status: str, note: str, page_url: str, revid, now_str: str) -> None:
    existing = cur.execute(
        "SELECT id FROM poem_sources WHERE poem_id = ? AND source_name = 'wikisource' AND source_url = ?",
        (poster["poem_id"], page_url),
    ).fetchone()
    if existing:
        cur.execute(
            "UPDATE poem_sources SET source_revision = ?, verification_status = ?, verification_note = ?, "
            "fetched_at = ?, verified_at = ? WHERE id = ?",
            (str(revid) if revid else None, status, note, now_str, now_str, existing[0]),
        )
    else:
        cur.execute(
            "INSERT INTO poem_sources (poem_id, source_name, source_url, source_type, source_revision, "
            "license, base_edition, verification_status, verification_note, fetched_at, verified_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (poster["poem_id"], "wikisource", page_url, "mediawiki_api",
             str(revid) if revid else None, "维基文库页面标注（按页面核查）", "维基文库电子文本",
             status, note, now_str, now_str),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="维基文库抽样核验（可选）")
    parser.add_argument("--limit", type=int, default=8, help="抽样作品数上限（默认 8）")
    parser.add_argument("--dataset", default="唐诗三百首", help="抽样来源数据集名称")
    args = parser.parse_args()

    app = get_app()
    conn = connect_sqlite(app)
    cur = conn.cursor()

    rows = cur.execute(
        "SELECT DISTINCT p.id, p.title, p.author FROM poems p "
        "JOIN poem_sources s ON s.poem_id = p.id "
        "WHERE s.source_url LIKE ? "
        "AND NOT EXISTS (SELECT 1 FROM poem_sources w WHERE w.poem_id = p.id AND w.source_name = 'wikisource') "
        "ORDER BY LENGTH(p.title), p.id LIMIT ?",
        (f"%{quote(args.dataset)}%", args.limit),
    ).fetchall()

    if not rows:
        print(f"[wikisource] 没有可抽样核验的新作品（数据集={args.dataset}），可尝试调整 --dataset 或加大 --limit")
        return

    stats = {"verified": 0, "disputed": 0, "skipped": 0, "errors": 0}
    for idx, (pid, title, author) in enumerate(rows):
        line_row = cur.execute(
            "SELECT original_text, match_text FROM poem_lines WHERE poem_id = ? ORDER BY line_index LIMIT 1",
            (pid,),
        ).fetchone()
        if not line_row or len(line_row[1]) < 2:
            stats["skipped"] += 1
            continue
        first_match = line_row[1]
        poster = {"poem_id": pid}
        try:
            term = f"{title} {author}".strip()
            page_title = search_page(term)
            time.sleep(REQUEST_INTERVAL)
            if not page_title:
                stats["skipped"] += 1
                print(f"[wikisource] 跳过（未检索到页面）: {title} / {author}")
                continue
            page = fetch_page(page_title)
            time.sleep(REQUEST_INTERVAL)
            if not page:
                stats["skipped"] += 1
                print(f"[wikisource] 跳过（页面无正文）: {title} / {author}")
                continue
            page_hanzi = extract_hanzi(page["content"])
            ok = first_match in page_hanzi
            status = "VERIFIED" if ok else "DISPUTED"
            note = (
                f"抽样核验：维基文库页面「{page['page_title']}」包含作品首句（revid={page['revid']}）"
                if ok else
                f"抽样核验：维基文库页面「{page['page_title']}」未匹配到作品首句，可能为异文或不同版本"
            )
            page_url = f"https://zh.wikisource.org/wiki/{quote(page['page_title'], safe='')}"
            upsert_source(cur, poster, status, note, page_url,
                          page["revid"], fmt_dt(now_utc_naive()))
            conn.commit()
            stats["verified" if ok else "disputed"] += 1
            print(f"[wikisource] {status}: {title} / {author} -> {page['page_title']} (revid={page['revid']})")
        except requests.RequestException as exc:
            stats["errors"] += 1
            print(f"[wikisource] 网络错误（{title}）: {exc}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            stats["errors"] += 1
            print(f"[wikisource] 处理失败（{title}）: {exc}", file=sys.stderr)
        if idx < len(rows) - 1:
            time.sleep(REQUEST_INTERVAL)

    print("[wikisource] 汇总:", stats)
    conn.close()


if __name__ == "__main__":
    main()
