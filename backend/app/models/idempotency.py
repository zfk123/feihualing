from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.extensions import db
from app.utils.clock import utcnow


class IdempotencyRecord(db.Model):
    __tablename__ = "idempotency_records"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    request_id = Column(String(64), nullable=False)
    endpoint = Column(String(32), nullable=False)
    game_id = Column(Integer, nullable=True)
    response_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "request_id", name="uq_idempotency_user_request"),
    )
