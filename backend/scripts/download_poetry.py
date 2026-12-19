"""下载 chinese-poetry 原始数据（git 稀疏检出，原样保存）并生成 manifest.json。

用法：
    python scripts/download_poetry.py [--force]

说明：
- 使用 `git clone --depth 1 --filter=blob:none --sparse` + `git sparse-checkout --no-cone`
  检出仓库中诗、词、曲数据目录（全唐诗、全宋诗、全宋词、御定全唐詩、五代诗词、元曲、
  诗经、楚辞、曹操诗集、纳兰性德、水墨唐诗等），
  不检出蒙学/四书五经/论语/幽梦影等非诗、词、曲文集，以及 error/ 标注、authors 元数据、
  strains 平仄、rank 排行等非正文数据，也不消耗 GitHub API 限额。
- 原始文件不做任何修改；manifest.json 记录 commit、获取时间、文件清单与 URL。
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts._common import (
    DATASETS,
    EXCLUDED_FILES,
    MANIFEST_PATH,
    RAW_DIR,
    RAW_REPO_DIR,
    REPO_DIRNAME,
    REPO_URL,
    SOURCE_NAME,
    SPARSE_PATTERNS,
    blob_url,
    expand_dataset_files,
    load_manifest,
    now_utc_naive,
    raw_url,
)


def run_git(args, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=str(cwd), check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="下载 chinese-poetry 原始数据")
    parser.add_argument("--force", action="store_true", help="删除已有仓库后重新克隆")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    if args.force and RAW_REPO_DIR.exists():
        print(f"[download] --force 删除 {RAW_REPO_DIR}")
        shutil.rmtree(RAW_REPO_DIR)

    if not (RAW_REPO_DIR / ".git").exists():
        if RAW_REPO_DIR.exists():
            shutil.rmtree(RAW_REPO_DIR)
        print(f"[download] 克隆 {REPO_URL}（稀疏检出，仅所需数据集）...")
        run_git(["clone", "--depth", "1", "--filter=blob:none", "--sparse", REPO_URL, REPO_DIRNAME], RAW_DIR)
        run_git(["sparse-checkout", "set", "--no-cone", *SPARSE_PATTERNS], RAW_REPO_DIR)
    else:
        print("[download] 仓库已存在，重新应用稀疏检出规则（幂等）...")
        run_git(["sparse-checkout", "set", "--no-cone", *SPARSE_PATTERNS], RAW_REPO_DIR)

    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=str(RAW_REPO_DIR), text=True
    ).strip()

    old = load_manifest()
    if old and old.get("commit") == commit and old.get("fetched_at"):
        fetched_at = old["fetched_at"]
    else:
        fetched_at = now_utc_naive().isoformat(timespec="seconds")

    datasets_meta = []
    files = []
    for spec in DATASETS:
        paths = expand_dataset_files(spec)
        datasets_meta.append({
            "key": spec["key"], "name": spec["name"], "glob": spec["glob"],
            "file_count": len(paths),
        })
        for path in paths:
            rel = path.relative_to(RAW_REPO_DIR).as_posix()
            files.append({
                "dataset": spec["key"],
                "path": rel,
                "size": path.stat().st_size,
                "blob_url": blob_url(rel, commit),
                "raw_url": raw_url(rel, commit),
            })

    excluded = [
        {"path": path, "reason": reason, "exists": (RAW_REPO_DIR / path).exists()}
        for path, reason in EXCLUDED_FILES.items()
    ]

    manifest = {
        "source_name": SOURCE_NAME,
        "repo_url": REPO_URL,
        "commit": commit,
        "fetched_at": fetched_at,
        "license": "MIT",
        "license_file": "chinese-poetry/LICENSE",
        "repo_dir": REPO_DIRNAME,
        "datasets": datasets_meta,
        "file_count": len(files),
        "files": files,
        "excluded": excluded,
        "note": (
            "原始文件保持下载原样不改动；数据来自 chinese-poetry 公开数据集，"
            "其整理成果为 MIT 许可，上游文本版权与校勘状态不由此保证，"
            "所有导入记录默认标记 UNVERIFIED。"
        ),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[download] commit={commit}")
    print(f"[download] 数据文件数={len(files)}，manifest -> {MANIFEST_PATH}")
    for meta in datasets_meta:
        print(f"  - {meta['name']} ({meta['key']}): {meta['file_count']} 个文件")
    if not files:
        print("[download] 错误：未发现任何数据文件，请检查网络与稀疏检出结果", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
