from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from app.extensions import db
from app.utils.clock import utcnow


class Mistake(db.Model):
    __tablename__ = "mistakes"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False)
    keyword = Column(String(4), nullable=False)
    original_input = Column(Text, nullable=False)
    normalized_input = Column(Text, nullable=False)
    error_type = Column(String(24), nullable=False)
    error_reason = Column(Text, nullable=False)
    poem_line_id = Column(Integer, ForeignKey("poem_lines.id"), nullable=True)
    request_id = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    poem_line = relationship("PoemLine")

    __table_args__ = (
        Index("ix_mistakes_user_created", "user_id", "created_at"),
        Index("ix_mistakes_user_keyword", "user_id", "keyword"),
        Index("ix_mistakes_user_error_type", "user_id", "error_type"),
    )
