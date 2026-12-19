"""将 xu-520/Poetry-1 CSV 诗词导入 SQLite 暂存库（与现有题库及内部去重）。

用法（在 backend 目录，临时指向 SQLite 暂存库）：
    set DATABASE_URL=sqlite:///D:/feihualing/backend/data/feihualing.db
    python scripts/import_poetry1.py

去重规则：
- 以“简繁归一（OpenCC t2s）后的纯汉字正文”作为正文指纹：
  1. 与现有题库任一作品正文指纹相同 → 不新增作品，仅给命中的既有作品补充 Poetry-1 来源；
     （若规范化后的 (题目, 作者, 正文) 完全一致则优先归并到对应作品，否则归并到首个同正文作品）
  2. 与本数据集已导入作品正文指纹相同 → 内部去重，补充来源到首次出现的作品；
- 非法/损坏行（CSV 解析异常导致 内容 为空）跳过并计入 skipped_malformed；
- 正常记录保留原始题目/朝代/作者/内容（仅去除首尾空白），不修改汉字；
  Poetry-1 无文体字段，依据 cipai_2.txt 词牌/曲牌名表启发式标注：
  标题（含分隔符切分）命中词牌且朝代为元代/元末明初等 → 曲；命中词牌 → 词；否则 → 诗。
- 每批次写 import_runs（dataset='Poetry-1'），可中断后重跑（幂等：已入库作品会被识别为重复并跳过新增）。
"""
import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from opencc import OpenCC  # noqa: E402

from app.utils.text_norm import extract_hanzi  # noqa: E402
from scripts._common import (  # noqa: E402
    POETRY1_LICENSE,
    POETRY1_MANIFEST_PATH,
    POETRY1_RAW_DIR,
    POETRY1_SOURCE_NAME,
    POETRY1_SOURCE_NOTE,
    connect_sqlite,
    fmt_dt,
    get_app,
    now_utc_naive,
)

GITHUB_BLOB_BASE = "https://github.com/xu-520/Poetry-1/blob"
CSV_FIELDS = ["题目", "朝代", "作者", "内容"]
GENRE_SEPARATORS = ("·", "•", "・", "　", " ", "：", ":")


def sha256_content(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def load_manifest() -> dict:
    if not POETRY1_MANIFEST_PATH.exists():
        raise SystemExit(
            "未找到 poetry1_manifest.json，请先运行: python scripts/download_poetry1.py"
        )
    manifest = json.loads(POETRY1_MANIFEST_PATH.read_text(encoding="utf-8"))
    if not manifest.get("files"):
        raise SystemExit("poetry1_manifest.json 中没有数据文件")
    return manifest


def load_cipai() -> set:
    path = POETRY1_RAW_DIR / "cipai_2.txt"
    if not path.exists():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def detect_genre(title: str, dynasty: str, cipai: set) -> str:
    """Poetry-1 无文体列：按词牌/曲牌表与朝代启发式判定 诗/词/曲。"""
    text = (title or "").strip()
    candidates = [text]
    for sep in GENRE_SEPARATORS:
        if sep in text:
            candidates.extend(text.split(sep))
    for candidate in candidates:
        name = candidate.strip().strip("《》")
        if name and name in cipai:
            if "元" in (dynasty or ""):
                return "曲"
            return "词"
    return "诗"


def main() -> None:
    parser = argparse.ArgumentParser(description="导入 xu-520/Poetry-1 CSV 诗词到 SQLite 暂存库")
    parser.parse_args()

    manifest = load_manifest()
    commit = manifest["commit"]
    fetched_str = fmt_dt(now_utc_naive())  # 迁移/导入时间；manifest 保留原始获取时间
    if manifest.get("fetched_at"):
        from scripts._common import parse_dt
        parsed = parse_dt(manifest["fetched_at"])
        if parsed:
            fetched_str = fmt_dt(parsed)
    cipai = load_cipai()

    app = get_app()
    conn = connect_sqlite(app)
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-131072")
    cur = conn.cursor()
    rcur = conn.cursor()
    cc = OpenCC("t2s")

    # 1) 加载现有题库去重索引：简繁归一后的纯汉字正文 与 (题目, 作者, 正文) 三元组
    started = time.time()
    print("[poetry1] 构建现有题库去重索引（简繁归一 + 去标点）...", flush=True)
    existing_content_map = {}   # 简化正文指纹 -> 作品 id（取最早 id）
    existing_key_map = {}       # (简化题目, 简化作者, 简化正文指纹) -> 作品 id
    rcur.execute("SELECT id, title, author, content FROM poems ORDER BY id")
    existing_total = 0
    while True:
        chunk = rcur.fetchmany(2000)
        if not chunk:
            break
        for pid, title, author, content in chunk:
            existing_total += 1
            sc = cc.convert(extract_hanzi(content))
            if not sc:
                continue
            existing_content_map.setdefault(sc, pid)
            key = (cc.convert(title or ""), cc.convert(author or ""), sc)
            existing_key_map[key] = pid
        if existing_total % 100000 == 0:
            print(f"[poetry1]   已索引现有作品 {existing_total} 条（{time.time() - started:.1f}s）", flush=True)
    print(
        f"[poetry1] 现有作品 {existing_total} 条，去重正文指纹 {len(existing_content_map)} 个"
        f"（{time.time() - started:.1f}s）",
        flush=True,
    )

    new_content_map = {}        # 本次新导入作品的正文指纹 -> id
    new_key_map = {}            # 本次新导入作品的 (简题, 简作者, 简正文) -> id
    pending_sc = set()
    poem_batch = []             # 待写入 poems 的条目
    source_batch = []           # 待写入 poem_sources 的条目
    stats = {
        "dataset_key": "poetry1",
        "dataset": POETRY1_SOURCE_NAME,
        "raw_files": 0,
        "raw_records": 0,
        "inserted_poems": 0,
        "existing_poems": 0,
        "duplicate_records": 0,
        "sources_inserted": 0,
        "anomalies": 0,
        "failures": 0,
        "skipped_malformed": 0,
        "failure_details": [],
        "file_stats": [],
    }

    run_id = cur.execute(
        "INSERT INTO import_runs (dataset, source_version, status, started_at) VALUES (?,?,?,?)",
        (POETRY1_SOURCE_NAME, commit, "RUNNING", fmt_dt(now_utc_naive())),
    ).lastrowid
    conn.commit()

    def flush_sources() -> None:
        if not source_batch:
            return
        before = conn.total_changes
        cur.executemany(
            "INSERT OR IGNORE INTO poem_sources (poem_id, source_name, source_url, source_type, "
            "source_version, source_revision, license, base_edition, verification_status, "
            "verification_note, fetched_at, verified_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            source_batch,
        )
        stats["sources_inserted"] += conn.total_changes - before
        source_batch.clear()

    def add_source(pid: int, source_url: str) -> None:
        source_batch.append((
            pid, POETRY1_SOURCE_NAME, source_url, "github_dataset", commit, None,
            POETRY1_LICENSE, None, "UNVERIFIED", POETRY1_SOURCE_NOTE, fetched_str, None,
        ))
        if len(source_batch) >= 5000:
            flush_sources()

    def flush_poems() -> None:
        nonlocal poem_batch, pending_sc
        if not poem_batch:
            return
        now_str = fmt_dt(now_utc_naive())
        before_max = cur.execute("SELECT COALESCE(MAX(id), 0) FROM poems").fetchone()[0]
        cur.executemany(
            "INSERT INTO poems (title, author, dynasty, content, genre, normalized_content, "
            "source, content_hash, quality_flag, quality_note, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [
                (it[0], it[1], it[2], it[3], it[4], "", it[5], it[6],
                 it[10], it[11], now_str)
                for it in poem_batch
            ],
        )
        last_id = cur.lastrowid
        if last_id - before_max == len(poem_batch):
            pids = list(range(before_max + 1, last_id + 1))
        else:  # 兜底：按 content_hash 回读（理论上不会走到）
            id_map = {}
            for i in range(0, len(poem_batch), 500):
                chunk = poem_batch[i:i + 500]
                hashes = list({it[6] for it in chunk})
                ph = ",".join("?" * len(hashes))
                for pid, title, author, h in cur.execute(
                    f"SELECT id, title, author, content_hash FROM poems WHERE content_hash IN ({ph})",
                    hashes,
                ):
                    id_map[(title, author, h)] = pid
            pids = [id_map[(it[0], it[1], it[6])] for it in poem_batch]
        for item, pid in zip(poem_batch, pids):
            sc, key, source_url = item[7], item[8], item[9]
            if sc:
                new_content_map[sc] = pid
            new_key_map[key] = pid
            add_source(pid, source_url)
        poem_batch = []
        pending_sc = set()
        conn.commit()

    for file_entry in manifest["files"]:
        fname = file_entry["path"]
        fpath = POETRY1_RAW_DIR / fname
        source_url = f"{GITHUB_BLOB_BASE}/{commit}/{quote(fname)}"
        source_for_poem = f"Poetry-1/{fname}"
        file_stats = {
            "file": fname, "raw_rows": 0, "skipped_malformed": 0,
            "inserted": 0, "duplicate_existing": 0, "duplicate_internal": 0,
            "duplicate_existing_key": 0, "sources_inserted": 0,
        }
        src_before = stats["sources_inserted"]
        if not fpath.exists():
            stats["failures"] += 1
            stats["failure_details"].append(f"{fname}: 文件不存在")
            continue
        stats["raw_files"] += 1
        try:
            fh = fpath.open("r", encoding="utf-8-sig", newline="")
        except OSError as exc:
            stats["failures"] += 1
            stats["failure_details"].append(f"{fname}: 读取失败 {exc}")
            continue
        with fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames != CSV_FIELDS:
                stats["failures"] += 1
                stats["failure_details"].append(f"{fname}: CSV 表头异常 {reader.fieldnames}")
                continue
            for row in reader:
                stats["raw_records"] += 1
                file_stats["raw_rows"] += 1
                title = (row.get("题目") or "").strip()
                dynasty = (row.get("朝代") or "").strip()
                author = (row.get("作者") or "").strip()
                content = (row.get("内容") or "").strip()
                if not content:
                    # 上游 CSV 存在引号/换行损坏导致的错位行（内容为空）：跳过并记录
                    stats["skipped_malformed"] += 1
                    file_stats["skipped_malformed"] += 1
                    continue
                notes = []
                if not title:
                    title = "无题"
                    notes.append("标题为空")
                if not author:
                    author = "佚名"
                    notes.append("作者为空")
                if not dynasty:
                    dynasty = "不详"
                if notes:
                    stats["anomalies"] += 1

                h = extract_hanzi(content)
                sc = cc.convert(h)
                st = cc.convert(title)
                sa = cc.convert(author)
                key = (st, sa, sc) if sc else (st, sa, content)

                if sc:
                    if sc in existing_content_map:
                        pid = existing_key_map.get((st, sa, sc), existing_content_map[sc])
                        if (st, sa, sc) in existing_key_map:
                            file_stats["duplicate_existing_key"] += 1
                        add_source(pid, source_url)
                        stats["existing_poems"] += 1
                        file_stats["duplicate_existing"] += 1
                        continue
                    if sc in new_content_map:
                        pid = new_key_map.get((st, sa, sc), new_content_map[sc])
                        add_source(pid, source_url)
                        stats["duplicate_records"] += 1
                        file_stats["duplicate_internal"] += 1
                        continue
                    if sc in pending_sc:
                        flush_poems()
                        pid = new_key_map.get((st, sa, sc), new_content_map.get(sc))
                        if pid is not None:
                            add_source(pid, source_url)
                            stats["duplicate_records"] += 1
                            file_stats["duplicate_internal"] += 1
                            continue
                else:
                    if key in new_key_map:
                        add_source(new_key_map[key], source_url)
                        stats["duplicate_records"] += 1
                        file_stats["duplicate_internal"] += 1
                        continue

                chash = sha256_content(content)
                genre = detect_genre(title, dynasty, cipai)
                poem_batch.append(
                    (title, author, dynasty, content, genre, source_for_poem, chash, sc, key, source_url,
                     "ANOMALY" if notes else "OK", "; ".join(notes) if notes else None)
                )
                if sc:
                    pending_sc.add(sc)
                stats["inserted_poems"] += 1
                file_stats["inserted"] += 1
                if len(poem_batch) >= 1000 or not sc:
                    flush_poems()

        flush_poems()
        flush_sources()
        conn.commit()
        file_stats["sources_inserted"] = stats["sources_inserted"] - src_before
        stats["file_stats"].append(file_stats)
        print(
            f"[poetry1] {fname}: 行 {file_stats['raw_rows']}，损坏跳过 {file_stats['skipped_malformed']}，"
            f"新增 {file_stats['inserted']}，已有重复 {file_stats['duplicate_existing']}"
            f"（键完全一致 {file_stats['duplicate_existing_key']}），内部重复 {file_stats['duplicate_internal']}，"
            f"来源 +{file_stats['sources_inserted']}",
            flush=True,
        )

    flush_poems()
    flush_sources()
    stats["elapsed_seconds"] = round(time.time() - started, 2)
    cur.execute(
        "UPDATE import_runs SET status=?, finished_at=?, stats_json=? WHERE id=?",
        ("DONE", fmt_dt(now_utc_naive()), json.dumps(stats, ensure_ascii=False), run_id),
    )
    conn.commit()
    print(
        f"[poetry1] 完成：文件 {stats['raw_files']}，原始行 {stats['raw_records']}，"
        f"损坏跳过 {stats['skipped_malformed']}，新增作品 {stats['inserted_poems']}，"
        f"已有重复 {stats['existing_poems']}，内部重复 {stats['duplicate_records']}，"
        f"来源 +{stats['sources_inserted']}，失败 {stats['failures']}"
        f"（{stats['elapsed_seconds']}s）",
        flush=True,
    )
    conn.close()


if __name__ == "__main__":
    main()
