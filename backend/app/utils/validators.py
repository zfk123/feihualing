"""请求参数校验器：失败抛出统一 APIError(1000/400)。"""
import re
from typing import Any, Dict, Tuple

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.utils.text_norm import is_hanzi

_USERNAME_RE = re.compile(r"^[一-鿿A-Za-z0-9_]+$")
_ROOM_NAME_RE = re.compile(r"^[一-鿿A-Za-z0-9]+$")
_LETTER_RE = re.compile(r"[A-Za-z]")
_DIGIT_RE = re.compile(r"\d")


def _invalid(message: str) -> APIError:
    return APIError(Err.VALIDATION_ERROR, message)


def validate_username(username: Any) -> str:
    if not isinstance(username, str):
        raise _invalid("用户名不能为空")
    username = username.strip()
    if not (2 <= len(username) <= 30):
        raise _invalid("用户名长度需为 2~30 个字符")
    if not _USERNAME_RE.match(username):
        raise _invalid("用户名只能包含中文、英文、数字和下划线")
    return username


def validate_password(password: Any) -> str:
    if not isinstance(password, str):
        raise _invalid("密码长度需为 8~64 位")
    if not (8 <= len(password) <= 64):
        raise _invalid("密码长度需为 8~64 位")
    if not (_LETTER_RE.search(password) and _DIGIT_RE.search(password)):
        raise _invalid("密码需同时包含字母和数字")
    return password


def validate_room_name(room_name: Any) -> str:
    if not isinstance(room_name, str):
        raise _invalid("房间名称不能为空")
    name = room_name.strip()
    if not (2 <= len(name) <= 30):
        raise _invalid("房间名称长度需为 2~30 个字符")
    if not _ROOM_NAME_RE.match(name):
        raise _invalid("房间名称只能包含中文、英文和数字")
    return name


def validate_timeout_seconds(value: Any, min_s: int = 30, max_s: int = 120, default: int = 60) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid("超时时间需为 30~120 秒之间的整数")
    if not (min_s <= value <= max_s):
        raise _invalid("超时时间需为 30~120 秒之间的整数")
    return value


def validate_keyword_character(value: Any, field_name: str = "令字") -> str:
    if not isinstance(value, str) or len(value.strip()) != 1:
        raise _invalid(f"{field_name}必须是单个汉字")
    char = value.strip()
    if not is_hanzi(char):
        raise _invalid(f"{field_name}必须是单个汉字")
    return char


def validate_request_id(request_id: Any) -> str:
    if not isinstance(request_id, str) or not request_id.strip():
        raise _invalid("request_id 不能为空")
    request_id = request_id.strip()
    if len(request_id) > 64:
        raise _invalid("request_id 长度不能超过 64")
    return request_id


def parse_int_param(raw: Any, name: str, default: int) -> int:
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise _invalid(f"{name} 必须是整数")


def parse_pagination(args: Dict[str, Any], default_size: int = 10, max_size: int = 100) -> Tuple[int, int]:
    page = parse_int_param(args.get("page"), "page", 1)
    page_size = parse_int_param(args.get("page_size"), "page_size", default_size)
    if page < 1:
        raise _invalid("page 必须大于等于 1")
    if page_size < 1 or page_size > max_size:
        raise _invalid(f"page_size 需在 1~{max_size} 之间")
    return page, page_size
