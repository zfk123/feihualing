import logging

from flask import Flask
from werkzeug.exceptions import HTTPException

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.utils.responses import fail

logger = logging.getLogger(__name__)


def register_error_handlers(application: Flask) -> None:
    @application.errorhandler(APIError)
    def handle_api_error(exc: APIError):
        return fail(exc.error, message=exc.message, data=exc.data, http_status=exc.http_status)

    @application.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        mapping = {
            400: Err.VALIDATION_ERROR,
            401: Err.UNAUTHORIZED,
            403: Err.FORBIDDEN,
            404: Err.NOT_FOUND,
            405: Err.VALIDATION_ERROR,
            409: Err.CONFLICT,
        }
        err = mapping.get(exc.code, Err.INTERNAL_ERROR if (exc.code or 500) >= 500 else Err.VALIDATION_ERROR)
        return fail(err, message=exc.description if isinstance(exc.description, str) else err.message)

    @application.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        logger.exception("未处理异常: %s", exc)
        return fail(Err.INTERNAL_ERROR)
