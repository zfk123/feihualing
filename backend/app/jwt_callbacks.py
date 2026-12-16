from flask_jwt_extended import JWTManager

from app.errors.codes import Err
from app.extensions import db
from app.models import RevokedToken, User
from app.utils.responses import fail


def register_jwt_callbacks(jwt: JWTManager) -> None:
    @jwt.token_in_blocklist_loader
    def check_revoked(jwt_header, jwt_payload):
        jti = jwt_payload.get("jti")
        if not jti:
            return True
        return db.session.query(RevokedToken.id).filter_by(jti=jti).first() is not None

    @jwt.user_lookup_loader
    def lookup_user(jwt_header, jwt_payload):
        try:
            user_id = int(jwt_payload.get("sub"))
        except (TypeError, ValueError):
            return None
        user = db.session.get(User, user_id)
        if user is None or not user.is_active:
            return None
        if jwt_payload.get("ver") != user.token_version:
            return None
        return user

    @jwt.unauthorized_loader
    def missing_token(reason):
        return fail(Err.UNAUTHORIZED, message="未提供认证 Token")

    @jwt.invalid_token_loader
    def invalid_token(reason):
        return fail(Err.UNAUTHORIZED, message="Token 无效")

    @jwt.expired_token_loader
    def expired_token(jwt_header, jwt_payload):
        return fail(Err.UNAUTHORIZED, message="Token 已过期，请重新登录")

    @jwt.revoked_token_loader
    def revoked_token(jwt_header, jwt_payload):
        return fail(Err.UNAUTHORIZED, message="Token 已失效，请重新登录")

    @jwt.user_lookup_error_loader
    def user_lookup_error(jwt_header, jwt_payload):
        return fail(Err.UNAUTHORIZED, message="登录状态已失效，请重新登录")
