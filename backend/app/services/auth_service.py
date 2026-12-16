"""用户认证服务：注册、登录、登出（Token 吊销）、修改密码。"""
from typing import Optional, Tuple

from flask_jwt_extended import create_access_token
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.errors.codes import Err
from app.errors.exceptions import APIError
from app.extensions import db
from app.models import RevokedToken, User
from app.utils.clock import utcnow
from app.utils.validators import validate_password, validate_username


def register(username, password, confirm_password) -> User:
    username = validate_username(username)
    validate_password(password)
    if confirm_password != password:
        raise APIError(Err.VALIDATION_ERROR, "两次输入的密码不一致")
    if db.session.query(User.id).filter_by(username=username).first():
        raise APIError(Err.USERNAME_TAKEN)
    now = utcnow()
    user = User(
        username=username,
        password_hash=generate_password_hash(password),
        token_version=1,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise APIError(Err.USERNAME_TAKEN)
    return user


def login(username, password) -> Tuple[str, User]:
    if not isinstance(username, str) or not username.strip() or not isinstance(password, str) or not password:
        raise APIError(Err.VALIDATION_ERROR, "请输入用户名和密码")
    user = db.session.query(User).filter_by(username=username.strip()).first()
    if user is None or not check_password_hash(user.password_hash, password):
        raise APIError(Err.INVALID_CREDENTIALS)
    if not user.is_active:
        raise APIError(Err.ACCOUNT_DISABLED)
    token = create_access_token(identity=str(user.id), additional_claims={"ver": user.token_version})
    return token, user


def logout(jti: Optional[str]) -> None:
    if not jti:
        return
    exists = db.session.query(RevokedToken.id).filter_by(jti=jti).first()
    if exists is None:
        db.session.add(RevokedToken(jti=jti, revoked_at=utcnow()))
        db.session.commit()


def change_password(user: User, old_password, new_password, confirm_password=None) -> None:
    if not isinstance(old_password, str) or not check_password_hash(user.password_hash, old_password):
        raise APIError(Err.OLD_PASSWORD_INCORRECT)
    validate_password(new_password)
    if confirm_password is not None and confirm_password != new_password:
        raise APIError(Err.VALIDATION_ERROR, "两次输入的密码不一致")
    user.password_hash = generate_password_hash(new_password)
    user.token_version = (user.token_version or 1) + 1  # 使全部旧 Token 失效
    user.updated_at = utcnow()
    db.session.commit()
