from typing import Dict

from flask import request


def json_body() -> Dict:
    """安全解析 JSON 请求体；非对象一律视为空字典。"""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}
