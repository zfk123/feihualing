"""解析 chinese-poetry 原始数据并幂等导入 poems / poem_sources。

用法：
    python scripts/import_poetry.py [--dataset KEY ...]

要点：
- content 原样保存（段落以 \\n 连接）；content_hash 基于统一换行后的正文；
- (title, author, content_hash) 幂等去重；同文本多来源 → 一条 poem + 多条 poem_sources；
- 标题/作者/原文缺失的记录以异常标记（ANOMALY）保留，不删除、不擅改；
- 每个文件一个事务批次，可重复执行、可中断续跑；每批次写 import_runs。
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts._common import (
    DATASETS,
    RAW_REPO_DIR,
    SOURCE_LICENSE,
    SOURCE_NAME,
    SOURCE_NOTE,
    blob_url,
    connect_sqlite,
    expand_dataset_files,
    find_dataset,
    fmt_dt,
    get_app,
    load_manifest,
    now_utc_naive,
    parse_dt,
    parse_record,
)


def sha256_content(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="导入 chinese-poetry 作品数据")
    parser.add_argument("--dataset", action="append", help="仅导入指定数据集 key（可多次）")
    args = parser.parse_args()

    manifest = load_manifest()
    if manifest is None:
        print("未找到 manifest.json，请先运行: python scripts/download_poetry.py", file=sys.stderr)
        sys.exit(1)
    commit = manifest.get("commit")
    fetched_dt = parse_dt(manifest.get("fetched_at")) or now_utc_naive()
    fetched_str = fmt_dt(fetched_dt)

    specs = [find_dataset(k) for k in args.dataset] if args.dataset else DATASETS

    app = get_app()
    conn = connect_sqlite(app)
    cur = conn.cursor()

    key_map = {}
    for pid, title, author, chash in cur.execute("SELECT id, title, author, content_hash FROM poems"):
        key_map[(title, author, chash)] = pid
    print(f"[import] 库中已有作品 {len(key_map)} 条")

    run_new_keys = set()
    grand = {"raw_files": 0, "raw_records": 0, "inserted_poems": 0, "existing_poems": 0,
             "duplicate_records": 0, "sources_inserted": 0, "anomalies": 0, "failures": 0}

    for spec in specs:
        files = expand_dataset_files(spec)
        if not files:
            print(f"[import] 跳过 {spec['name']}({spec['key']}): 未找到原始文件")
            continue

        started = time.time()
        run_id = cur.execute(
            "INSERT INTO import_runs (dataset, source_version, status, started_at) VALUES (?,?,?,?)",
            (spec["name"], commit, "RUNNING", fmt_dt(now_utc_naive())),
        ).lastrowid
        conn.commit()

        stats = {"dataset_key": spec["key"], "dataset": spec["name"], "raw_files": 0, "raw_records": 0,
                 "inserted_poems": 0, "existing_poems": 0, "duplicate_records": 0,
                 "sources_inserted": 0, "anomalies": 0, "failures": 0, "failure_details": []}

        for fpath in files:
            rel = fpath.relative_to(RAW_REPO_DIR).as_posix()
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    records = json.load(fh)
            except Exception as exc:  # noqa: BLE001
                stats["failures"] += 1
                stats["failure_details"].append(f"{rel}: 读取失败 {exc}")
                continue
            if not isinstance(records, list):
                stats["failures"] += 1
                stats["failure_details"].append(f"{rel}: 顶层不是数组")
                continue

            stats["raw_files"] += 1
            stats["raw_records"] += len(records)
            source_url = blob_url(rel, commit)
            source_for_poem = f"chinese-poetry/{rel}"

            batch_new = []            # (parsed, content, chash, key)
            batch_seen = set()
            pending_sources = []      # (key, base_edition)
            existing_sources = []     # (poem_id, base_edition)

            for rec in records:
                try:
                    parsed = parse_record(spec, rec)
                except Exception as exc:  # noqa: BLE001
                    stats["failures"] += 1
                    stats["failure_details"].append(f"{rel}: 解析失败 {exc}")
                    continue
                if parsed is None:
                    continue
                content = parsed["content"]
                chash = sha256_content(content)
                key = (parsed["title"], parsed["author"], chash)
                pid = key_map.get(key)
                if pid is not None:
                    if key in run_new_keys:
                        stats["duplicate_records"] += 1
                    else:
                        stats["existing_poems"] += 1
                    existing_sources.append((pid, parsed["base_edition"]))
                elif key in batch_seen:
                    stats["duplicate_records"] += 1
                    pending_sources.append((key, parsed["base_edition"]))
                else:
                    batch_seen.add(key)
                    batch_new.append((parsed, content, chash, key))
                    pending_sources.append((key, parsed["base_edition"]))

            now_str = fmt_dt(now_utc_naive())
            if batch_new:
                cur.executemany(
                    "INSERT INTO poems (title, author, dynasty, content, genre, normalized_content, "
                    "source, content_hash, quality_flag, quality_note, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    [
                        (p["title"], p["author"], p["dynasty"], content, p["genre"], "",
                         source_for_poem, chash,
                         "ANOMALY" if p["notes"] else "OK",
                         "; ".join(p["notes"]) if p["notes"] else None, now_str)
                        for (p, content, chash, _key) in batch_new
                    ],
                )
                stats["inserted_poems"] += len(batch_new)
                stats["anomalies"] += sum(1 for (p, _c, _h, _k) in batch_new if p["notes"])

                hashes = list({h for (_p, _c, h, _k) in batch_new})
                for i in range(0, len(hashes), 500):
                    chunk = hashes[i:i + 500]
                    placeholders = ",".join("?" * len(chunk))
                    rows = cur.execute(
                        f"SELECT id, title, author, content_hash FROM poems WHERE content_hash IN ({placeholders})",
                        chunk,
                    ).fetchall()
                    for pid, title, author, h in rows:
                        key_map[(title, author, h)] = pid
                for (_p, _c, _h, key) in batch_new:
                    run_new_keys.add(key)

            source_rows = []
            for pid, base_ed in existing_sources:
                source_rows.append((pid, SOURCE_NAME, source_url, "github_dataset", commit, None,
                                    SOURCE_LICENSE, base_ed, "UNVERIFIED", SOURCE_NOTE, fetched_str, None))
            for key, base_ed in pending_sources:
                pid = key_map.get(key)
                if pid is None:
                    stats["failures"] += 1
                    stats["failure_details"].append(f"{rel}: 无法回读新作品 ID")
                    continue
                source_rows.append((pid, SOURCE_NAME, source_url, "github_dataset", commit, None,
                                    SOURCE_LICENSE, base_ed, "UNVERIFIED", SOURCE_NOTE, fetched_str, None))
            if source_rows:
                before = conn.total_changes
                cur.executemany(
                    "INSERT OR IGNORE INTO poem_sources (poem_id, source_name, source_url, source_type, "
                    "source_version, source_revision, license, base_edition, verification_status, "
                    "verification_note, fetched_at, verified_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    source_rows,
                )
                stats["sources_inserted"] += conn.total_changes - before
            conn.commit()

        stats["elapsed_seconds"] = round(time.time() - started, 2)
        cur.execute(
            "UPDATE import_runs SET status=?, finished_at=?, stats_json=? WHERE id=?",
            ("DONE", fmt_dt(now_utc_naive()), json.dumps(stats, ensure_ascii=False), run_id),
        )
        conn.commit()

        for k in grand:
            grand[k] += stats[k]
        print(
            f"[import] {spec['name']}: 文件 {stats['raw_files']}，原始 {stats['raw_records']}，"
            f"新增 {stats['inserted_poems']}，已存在 {stats['existing_poems']}，"
            f"重复 {stats['duplicate_records']}，异常 {stats['anomalies']}，"
            f"来源 {stats['sources_inserted']}，失败 {stats['failures']}（{stats['elapsed_seconds']}s）"
        )

    print("[import] 合计:", json.dumps(grand, ensure_ascii=False))
    conn.close()


if __name__ == "__main__":
    main()
