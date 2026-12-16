from typing import Any, Optional

from app.errors.codes import ErrorDef


class APIError(Exception):
    """业务异常：携带统一错误码、HTTP 状态与可读消息。"""

    def __init__(self, error: ErrorDef, message: Optional[str] = None, data: Any = None):
        self.error = error
        self.code = error.code
        self.http_status = error.http_status
        self.message = message or error.message
        self.data = data
        super().__init__(self.message)
