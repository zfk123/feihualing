from sqlalchemy import Column, DateTime, Integer, String

from app.extensions import db
from app.utils.clock import utcnow


class RevokedToken(db.Model):
    __tablename__ = "revoked_tokens"

    id = Column(Integer, primary_key=True)
    jti = Column(String(64), nullable=False, unique=True)
    revoked_at = Column(DateTime, nullable=False, default=utcnow)
