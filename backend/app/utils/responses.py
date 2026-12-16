from typing import Any, Optional

from flask import jsonify

from app.errors.codes import ErrorDef


def ok(data: Any = None, message: str = "success"):
    return jsonify({"code": 0, "message": message, "data": data})


def fail(error: ErrorDef, message: Optional[str] = None, data: Any = None, http_status: Optional[int] = None):
    response = jsonify({"code": error.code, "message": message or error.message, "data": data})
    response.status_code = http_status or error.http_status
    return response
