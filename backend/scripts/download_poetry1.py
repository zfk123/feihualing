"""下载 xu-520/Poetry-1 原始 CSV 数据并生成 poetry1_manifest.json。

用法：
    python scripts/download_poetry1.py [--force]

说明：
- Poetry-1（https://github.com/xu-520/Poetry-1）按朝代提供 30 个 CSV 文件
  （UTF-8 BOM，字段：题目、朝代、作者、内容），共约 85 万首古诗词；
  另含 cipai_2.txt 词牌/曲牌名表（用于启发式区分词/曲与诗）。
- 使用 git clone --depth 1 拉取到 backend/data/raw/poetry-1/，原样保存不修改；
  manifest 记录 commit、获取时间、文件清单与大小。
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts._common import (  # noqa: E402
    POETRY1_MANIFEST_PATH,
    POETRY1_RAW_DIR,
    POETRY1_REPO_URL,
    now_utc_naive,
)

GITHUB_BLOB_BASE = "https://github.com/xu-520/Poetry-1/blob"


def _load_old_manifest():
    if not POETRY1_MANIFEST_PATH.exists():
        return None
    try:
        return json.loads(POETRY1_MANIFEST_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="下载 xu-520/Poetry-1 原始 CSV 数据")
    parser.add_argument("--force", action="store_true", help="删除已有仓库后重新克隆")
    args = parser.parse_args()

    POETRY1_MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    if args.force and POETRY1_RAW_DIR.exists():
        print(f"[download-poetry1] --force 删除 {POETRY1_RAW_DIR}")
        shutil.rmtree(POETRY1_RAW_DIR)

    if not (POETRY1_RAW_DIR / ".git").exists():
        if POETRY1_RAW_DIR.exists():
            shutil.rmtree(POETRY1_RAW_DIR)
        print(f"[download-poetry1] 克隆 {POETRY1_REPO_URL} ...")
        subprocess.run(
            ["git", "clone", "--depth", "1", POETRY1_REPO_URL, str(POETRY1_RAW_DIR)],
            check=True,
        )
    else:
        print("[download-poetry1] 仓库已存在，直接读取当前提交（如需更新请使用 --force）")

    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=str(POETRY1_RAW_DIR), text=True
    ).strip()

    old = _load_old_manifest()
    if old and old.get("commit") == commit and old.get("fetched_at"):
        fetched_at = old["fetched_at"]
    else:
        fetched_at = now_utc_naive().isoformat(timespec="seconds")

    files = []
    for path in sorted(POETRY1_RAW_DIR.glob("*.csv")):
        rel = path.name
        files.append({
            "path": rel,
            "size": path.stat().st_size,
            "blob_url": f"{GITHUB_BLOB_BASE}/{commit}/{quote(rel)}",
        })

    cipai_path = POETRY1_RAW_DIR / "cipai_2.txt"
    manifest = {
        "source_name": "Poetry-1",
        "repo_url": POETRY1_REPO_URL,
        "commit": commit,
        "fetched_at": fetched_at,
        "license": "MIT (repository) / upstream text licensing separate",
        "license_file": "LICENSE",
        "readme_file": "README.md",
        "cipai_file": "cipai_2.txt" if cipai_path.exists() else None,
        "file_count": len(files),
        "files": files,
        "note": (
            "原始 CSV 文件保持下载原样不改动；数据来自 xu-520/Poetry-1（上游据 README 摘自互联网），"
            "仓库整理成果为 MIT 许可，上游文本版权与校勘状态不由此保证，所有导入记录默认标记 UNVERIFIED。"
            "导入时按简繁归一后的纯汉字正文与现有题库及本数据集内部去重。"
        ),
    }
    POETRY1_MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"[download-poetry1] commit={commit}")
    print(f"[download-poetry1] CSV 文件数={len(files)}，manifest -> {POETRY1_MANIFEST_PATH}")
    if not files:
        print("[download-poetry1] 错误：未发现 CSV 数据文件", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
