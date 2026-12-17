from sqlalchemy import Boolean, Column, DateTime, Integer, String, text

from app.extensions import db
from app.utils.clock import utcnow


class User(db.Model):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(30), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)
    token_version = Column(Integer, nullable=False, default=1)
    is_active = Column(Boolean, nullable=False, default=True)
    is_bot = Column(Boolean, nullable=False, default=False, server_default=text("0"))
    # 自定义头像文件名（位于 AVATAR_UPLOAD_DIR）；为空时前端按用户名自动生成默认头像
    avatar_filename = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
