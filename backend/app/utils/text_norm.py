"""诗词文本规范化与拆分工具。

规则：
- 仅规范空白与常见标点（全半角统一、英文标点转中文标点），
  运行时/入库时绝不修改汉字、不做繁简转换、不做拼音/同音字/模糊匹配。
- match_text 仅保留汉字（CJK 基本区 + 扩展 A 区），用于精确匹配与索引。
"""
import re
import unicodedata
from typing import Dict, List, Tuple

_PUNCT_TRANSLATION = str.maketrans({
    ",": "，", "?": "？", "!": "！", ";": "；", ":": "：", ".": "。",
    "(": "（", ")": "）",
})
_ZERO_WIDTH_RE = re.compile(r"[​‌‍⁠﻿]")
_WS_RE = re.compile(r"\s+")
_NEWLINE_RE = re.compile(r"[\r\n]+")

# 句读拆分标点（含全角/半角形式）
_SPLIT_DELIMS = set("，。！？；：、,.;!?:!?…")


def is_hanzi(ch: str) -> bool:
    code = ord(ch)
    return 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF


def _clean_segment(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _ZERO_WIDTH_RE.sub("", text)
    text = text.translate(_PUNCT_TRANSLATION)
    text = _WS_RE.sub("", text)
    return text


def normalize_text(text: str, keep_newlines: bool = False) -> str:
    """规范化空白与标点。keep_newlines=True 时保留段落换行（用于作品正文）。"""
    if not text:
        return ""
    if keep_newlines:
        parts = [_clean_segment(p) for p in _NEWLINE_RE.split(text)]
        return "\n".join(p for p in parts if p)
    return _clean_segment(text)


def extract_hanzi(text: str) -> str:
    """仅保留汉字字符；不做任何字形变换。"""
    if not text:
        return ""
    return "".join(ch for ch in text if is_hanzi(ch))


def normalize_input(raw: str) -> Tuple[str, str]:
    """规范化玩家输入，返回 (normalized_text, match_text)。"""
    normalized = normalize_text(raw or "", keep_newlines=False)
    return normalized, extract_hanzi(normalized)


def split_poem_content(content: str) -> List[Dict[str, str]]:
    """按句读标点把作品正文拆分为诗句列表。

    每条：original_text（保留句末标点的原文）、normalized_text、match_text。
    纯标点/空白片段（无汉字）会被丢弃；不改动任何汉字与原始标点。
    """
    segments: List[str] = []
    for raw_line in _NEWLINE_RE.split(content or ""):
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        buf: List[str] = []
        for ch in raw_line:
            buf.append(ch)
            if ch in _SPLIT_DELIMS:
                seg = "".join(buf).strip()
                buf = []
                if seg:
                    segments.append(seg)
        tail = "".join(buf).strip()
        if tail:
            segments.append(tail)

    lines: List[Dict[str, str]] = []
    for seg in segments:
        match_text = extract_hanzi(seg)
        if not match_text:
            continue
        lines.append({
            "original_text": seg,
            "normalized_text": normalize_text(seg),
            "match_text": match_text,
        })
    return lines
