from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.extensions import db
from app.models.enums import KeywordMode, RoomStatus
from app.utils.clock import utcnow


class GameRoom(db.Model):
    __tablename__ = "game_rooms"

    id = Column(Integer, primary_key=True)
    room_name = Column(String(30), nullable=False)
    host_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(10), nullable=False, default=RoomStatus.WAITING.value)
    keyword_mode = Column(String(10), nullable=False, default=KeywordMode.RANDOM.value)
    custom_keyword = Column(String(4), nullable=True)
    # 邀请机器人入座时选择的难度（EASY/NORMAL/HARD）；无机器人时为空
    bot_difficulty = Column(String(10), nullable=True)
    timeout_seconds = Column(Integer, nullable=False, default=60)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    host = relationship("User")
    players = relationship(
        "GamePlayer", back_populates="room", cascade="all, delete-orphan",
        order_by="GamePlayer.id",
    )

    __table_args__ = (
        CheckConstraint(
            "timeout_seconds >= 30 AND timeout_seconds <= 120",
            name="ck_game_rooms_timeout_range",
        ),
        Index("ix_game_rooms_status", "status"),
        Index("ix_game_rooms_host_id", "host_id"),
        Index("ix_game_rooms_created_at", "created_at"),
    )


class GamePlayer(db.Model):
    __tablename__ = "game_players"

    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("game_rooms.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    joined_at = Column(DateTime, nullable=False, default=utcnow)

    room = relationship("GameRoom", back_populates="players")
    user = relationship("User")

    __table_args__ = (
        UniqueConstraint("room_id", "user_id", name="uq_game_players_room_user"),
        Index("ix_game_players_user_id", "user_id"),
    )
