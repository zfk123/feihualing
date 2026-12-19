"""数据管道脚本公共工具：路径、数据集定义、manifest、SQLite 连接。"""
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:  # Windows 控制台中文输出
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

DATA_DIR = BACKEND_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
REPO_DIRNAME = "chinese-poetry"
RAW_REPO_DIR = RAW_DIR / REPO_DIRNAME
PROCESSED_DIR = DATA_DIR / "processed"
REPORTS_DIR = DATA_DIR / "reports"
MANIFEST_PATH = RAW_DIR / "manifest.json"

# 第二数据源：xu-520/Poetry-1（CSV：题目,朝代,作者,内容）
POETRY1_REPO_URL = "https://github.com/xu-520/Poetry-1"
POETRY1_RAW_DIR = RAW_DIR / "poetry-1"
POETRY1_MANIFEST_PATH = RAW_DIR / "poetry1_manifest.json"
POETRY1_SOURCE_NAME = "Poetry-1"
POETRY1_LICENSE = "MIT (repository) / upstream text licensing separate"
POETRY1_SOURCE_NOTE = "来自 xu-520/Poetry-1 数据集整理，未经学术校勘核验"

REPO_URL = "https://github.com/chinese-poetry/chinese-poetry"
SOURCE_NAME = "chinese-poetry"
GITHUB_BLOB_BASE = "https://github.com/chinese-poetry/chinese-poetry/blob"
RAW_URL_BASE = "https://raw.githubusercontent.com/chinese-poetry/chinese-poetry"
SOURCE_LICENSE = "MIT (repository) / upstream text licensing separate"
SOURCE_NOTE = "来自 chinese-poetry 数据集整理，未经学术校勘核验"

# sparse-checkout（--no-cone）检出规则：只检出 chinese-poetry 仓库中的诗、词、曲数据集
# （不检出蒙学/四书五经/论语/幽梦影等非诗、词、曲文集，以及 error/authors/strains/rank/loader 等非正文数据）
SPARSE_PATTERNS = [
    "/LICENSE",
    "/README.md",
    "/全唐诗/README.md",
    "/全唐诗/poet.tang.*.json",
    "/全唐诗/poet.song.*.json",
    "/全唐诗/唐诗三百首.json",
    "/全唐诗/唐诗补录.json",
    "/宋词/README.md",
    "/宋词/ci.song.*.json",
    "/宋词/宋词三百首.json",
    "/五代诗词/",
    "/元曲/",
    "/诗经/",
    "/楚辞/",
    "/曹操诗集/",
    "/纳兰性德/",
    "/水墨唐诗/",
    "/御定全唐詩/",
]

DATASETS: List[Dict] = [
    {"key": "tang", "name": "全唐诗", "parser": "tang", "glob": "全唐诗/poet.tang.*.json", "dynasty": "唐", "genre": "诗"},
    {"key": "tang300", "name": "唐诗三百首", "parser": "tang", "glob": "全唐诗/唐诗三百首.json", "dynasty": "唐", "genre": "诗", "tags_base_edition": True},
    {"key": "songshi", "name": "全宋诗", "parser": "tang", "glob": "全唐诗/poet.song.*.json", "dynasty": "宋", "genre": "诗"},
    {"key": "tang_bulu", "name": "唐诗补录", "parser": "tang", "glob": "全唐诗/唐诗补录.json", "dynasty": "唐", "genre": "诗", "base_edition_field": "notes"},
    {"key": "yuding_tang", "name": "御定全唐詩", "parser": "yuding", "glob": "御定全唐詩/json/*.json"},
    {"key": "shuimo_tang", "name": "水墨唐诗", "parser": "shuimo_tang", "glob": "水墨唐诗/shuimotangshi.json"},
    {"key": "songci", "name": "全宋词", "parser": "ci", "glob": "宋词/ci.song.*.json"},
    {"key": "songci300", "name": "宋词三百首", "parser": "ci", "glob": "宋词/宋词三百首.json", "tags_base_edition": True},
    {"key": "huajianji", "name": "花间集", "parser": "huajianji", "glob": "五代诗词/huajianji/huajianji-[1-9x]-juan.json"},
    {"key": "nantang", "name": "南唐二主词", "parser": "nantang", "glob": "五代诗词/nantang/poetrys.json"},
    {"key": "yuanqu", "name": "元曲", "parser": "yuanqu", "glob": "元曲/yuanqu.json"},
    {"key": "shijing", "name": "诗经", "parser": "shijing", "glob": "诗经/shijing.json"},
    {"key": "chuci", "name": "楚辞", "parser": "chuci", "glob": "楚辞/chuci.json"},
    {"key": "caocao", "name": "曹操诗集", "parser": "caocao", "glob": "曹操诗集/caocao.json"},
    {"key": "nalan", "name": "纳兰性德诗集", "parser": "nalan", "glob": "纳兰性德/纳兰性德诗集.json"},
]

# 已知非诗、词、曲或非正文文件与目录（记录到 manifest 与报告）
EXCLUDED_FILES = {
    "五代诗词/huajianji/huajianji-0-preface.json": "《花间集序》为散文，非诗词作品，不导入",
    "全唐诗/authors.tang.json": "作者简介元数据，非诗词正文",
    "全唐诗/authors.song.json": "作者简介元数据，非诗词正文",
    "全唐诗/表面结构字.json": "汉字字形/Unicode 映射元数据，非诗词正文",
    "全唐诗/error/": "上游错误标注/纠错记录目录，非诗词正文",
    "宋词/author.song.json": "作者元数据，非诗词正文",
    "宋词/ci.db": "全宋词 SQLite 中间库（与 JSON 数据重复）",
    "宋词/UpdateCi.py": "数据更新脚本，非数据",
    "宋词/main.py": "示例脚本，非数据",
    "五代诗词/nantang/authors.json": "作者元数据，非诗词正文",
    "五代诗词/nantang/intro.json": "简介元数据，非诗词正文",
    "蒙学/": "蒙学读物（三字经/千字文/弟子规/古文观止等），非诗、词、曲，不纳入飞花令题库",
    "四书五经/": "儒家经典散文/语录，非诗、词、曲，不纳入飞花令题库",
    "论语/": "语录体经典，非诗、词、曲，不纳入飞花令题库",
    "幽梦影/": "清代小品文集，非诗、词、曲，不纳入飞花令题库",
    "strains/": "诗词平仄标注目录（与诗句一一对应的附加标注，非诗词正文）",
    "rank/": "诗词搜索热度排行统计目录，非诗词正文",
    "loader/": "数据加载示例代码与配置，非诗词正文",
}


def now_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fmt_dt(dt: datetime) -> str:
    """与 SQLAlchemy 在 SQLite 中的 DateTime 存储格式一致。"""
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")


def parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    value = value.strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def find_dataset(key: str) -> Dict:
    for spec in DATASETS:
        if spec["key"] == key or spec["name"] == key:
            return spec
    raise KeyError(f"未知数据集: {key}（可选: {', '.join(d['key'] for d in DATASETS)}）")


def expand_dataset_files(spec: Dict) -> List[Path]:
    if not RAW_REPO_DIR.exists():
        return []
    return sorted(p for p in RAW_REPO_DIR.glob(spec["glob"]) if p.is_file())


def blob_url(rel_path: str, commit: Optional[str]) -> str:
    ref = commit or "master"
    return f"{GITHUB_BLOB_BASE}/{ref}/{quote(rel_path, safe='/')}"


def raw_url(rel_path: str, commit: Optional[str]) -> str:
    ref = commit or "master"
    return f"{RAW_URL_BASE}/{ref}/{quote(rel_path, safe='/')}"


def load_manifest() -> Optional[Dict]:
    if not MANIFEST_PATH.exists():
        return None
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def get_commit(manifest: Optional[Dict] = None) -> Optional[str]:
    if manifest and manifest.get("commit"):
        return manifest["commit"]
    return None


def finalize_parsed(
    title: Optional[str],
    author: Optional[str],
    dynasty: str,
    genre: str,
    paragraphs,
    base_edition: Optional[str] = None,
    notes: Optional[List[str]] = None,
) -> Dict:
    """规范化解析结果：空标题/作者/原文以异常标记保留，不删除、不擅改原文。"""
    notes = list(notes or [])
    title = (title or "").strip()
    author = (author or "").strip()
    if not title:
        title = "无题"
        notes.append("标题为空")
    if not author:
        author = "佚名"
        notes.append("作者为空")
    if isinstance(paragraphs, str):
        paragraphs = [paragraphs]
    paras = [str(p).strip() for p in (paragraphs or []) if p is not None and str(p).strip()]
    content = "\n".join(paras).strip()
    if not content:
        notes.append("原文为空")
    return {
        "title": title,
        "author": author,
        "dynasty": dynasty,
        "genre": genre,
        "content": content,
        "base_edition": base_edition,
        "notes": notes,
    }


def parse_record(spec: Dict, rec: Dict) -> Optional[Dict]:
    """把单条原始 JSON 记录解析为规范化作品字典；返回 None 表示排除。"""
    if not isinstance(rec, dict):
        raise ValueError("记录不是 JSON 对象")
    parser = spec["parser"]
    notes: List[str] = []
    base_edition: Optional[str] = None

    if parser == "tang":
        title = rec.get("title")
        author = rec.get("author")
        paragraphs = rec.get("paragraphs") or []
        dynasty = spec.get("dynasty") or "唐"
        genre = spec.get("genre") or "诗"
        if spec.get("tags_base_edition"):
            tags = [str(t).strip() for t in (rec.get("tags") or []) if str(t).strip()]
            base_edition = "、".join(tags) or None
    elif parser == "yuding":
        title = rec.get("title")
        author = rec.get("author")
        paragraphs = rec.get("paragraphs") or []
        dynasty, genre = "唐", "诗"
        volume = (rec.get("volume") or "").strip()
        base_edition = volume or "御定全唐詩"
    elif parser == "shuimo_tang":
        title = rec.get("title")
        author = rec.get("author")
        paragraphs = rec.get("paragraphs") or []
        dynasty, genre = "唐", "诗"
        base_edition = "水墨唐诗"
    elif parser == "ci":
        title = rec.get("rhythmic")
        author = rec.get("author")
        paragraphs = rec.get("paragraphs") or []
        dynasty, genre = "宋", "词"
        if spec.get("tags_base_edition"):
            tags = [str(t).strip() for t in (rec.get("tags") or []) if str(t).strip()]
            base_edition = "、".join(tags) or None
    elif parser == "huajianji":
        title = rec.get("title")
        author = rec.get("author")
        paragraphs = rec.get("paragraphs") or []
        dynasty, genre = "五代", "词"
    elif parser == "nantang":
        title = rec.get("title") or rec.get("rhythmic")
        author = rec.get("author")
        paragraphs = rec.get("paragraphs") or []
        dynasty, genre = "五代", "词"
    elif parser == "yuanqu":
        dynasty_raw = (rec.get("dynasty") or "").strip()
        dynasty = {"yuan": "元", "tang": "唐", "song": "宋"}.get(dynasty_raw, dynasty_raw or "元")
        title = rec.get("title")
        author = rec.get("author")
        paragraphs = rec.get("paragraphs") or []
        genre = "曲"
    elif parser == "shijing":
        title = rec.get("title")
        author = "佚名"
        paragraphs = rec.get("content") or []
        dynasty, genre = "先秦", "诗经"
        chapter = (rec.get("chapter") or "").strip()
        section = (rec.get("section") or "").strip()
        base_edition = "·".join(x for x in (chapter, section) if x) or None
    elif parser == "chuci":
        title = rec.get("title")
        author = rec.get("author")
        paragraphs = rec.get("content") or []
        dynasty, genre = "先秦", "楚辞"
        base_edition = (rec.get("section") or "").strip() or None
    elif parser == "caocao":
        title = rec.get("title")
        author = "曹操"
        paragraphs = rec.get("paragraphs") or []
        dynasty, genre = "汉", "诗"
    elif parser == "nalan":
        title = rec.get("title")
        author = rec.get("author") or "纳兰性德"
        paragraphs = rec.get("para") or []
        dynasty = "清"
        clean_title = (title or "").strip()
        genre = "词" if "·" in clean_title else "诗"
    else:  # pragma: no cover
        raise ValueError(f"未知 parser: {parser}")

    if spec.get("base_edition_field"):
        raw_edition = rec.get(spec["base_edition_field"])
        if isinstance(raw_edition, list):
            base_edition = "、".join(
                str(x).strip() for x in raw_edition if str(x).strip()
            ) or None
        elif raw_edition is not None and str(raw_edition).strip():
            base_edition = str(raw_edition).strip()

    return finalize_parsed(title, author, dynasty, genre, paragraphs, base_edition, notes)


def get_app():
    from app import create_app
    return create_app()


def sqlite_path_from_app(app) -> str:
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    prefix = "sqlite:///"
    if not uri.startswith(prefix):
        raise RuntimeError(
            "数据采集/导入脚本仅在 SQLite 暂存库上运行，完成后请执行 "
            "deploy/migrate_sqlite_to_mysql.py 迁入 MySQL。\n"
            "请临时设置 DATABASE_URL=sqlite:///绝对路径/feihualing.db 后再运行脚本；"
            "当前数据库连接：" + uri.split("@")[-1]
        )
    return uri[len(prefix):]


def connect_sqlite(app) -> sqlite3.Connection:
    path = sqlite_path_from_app(app)
    conn = sqlite3.connect(path, timeout=60)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=60000")
    return conn
