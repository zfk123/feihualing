from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.extensions import db
from app.models.enums import GameStatus
from app.utils.clock import utcnow


class Game(db.Model):
    __tablename__ = "games"

    id = Column(Integer, primary_key=True)
    # 房间标识仅作记录引用；房间在等待解散/对局结束后即从数据库删除，故不设外键。
    room_id = Column(Integer, nullable=False)
    room_name = Column(String(30), nullable=False, default="", server_default="")
    keyword = Column(String(4), nullable=False)
    # 人机对局时的机器人难度快照（EASY/NORMAL/HARD）；真人局为 NULL
    bot_difficulty = Column(String(10), nullable=True)
    player1_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    player2_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    current_player_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(10), nullable=False, default=GameStatus.PLAYING.value)
    winner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    loser_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    end_reason = Column(String(24), nullable=True)
    timeout_seconds = Column(Integer, nullable=False)
    turn_number = Column(Integer, nullable=False, default=1)
    turn_started_at = Column(DateTime, nullable=False)
    turn_deadline = Column(DateTime, nullable=False)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    player1 = relationship("User", foreign_keys=[player1_id])
    player2 = relationship("User", foreign_keys=[player2_id])
    current_player = relationship("User", foreign_keys=[current_player_id])
    moves = relationship("GameMove", back_populates="game", order_by="GameMove.id")

    __table_args__ = (
        CheckConstraint(
            "timeout_seconds >= 30 AND timeout_seconds <= 120",
            name="ck_games_timeout_range",
        ),
        Index("ix_games_status_deadline", "status", "turn_deadline"),
        Index("ix_games_room_id", "room_id"),
        Index("ix_games_player1_id", "player1_id"),
        Index("ix_games_player2_id", "player2_id"),
        Index("ix_games_current_player_id", "current_player_id"),
    )


class GameMove(db.Model):
    __tablename__ = "game_moves"

    id = Column(Integer, primary_key=True)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False)
    player_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    poem_line_id = Column(Integer, ForeignKey("poem_lines.id"), nullable=True)
    end_line_id = Column(Integer, ForeignKey("poem_lines.id"), nullable=True)
    line_count = Column(Integer, nullable=False, default=0)
    submitted_text = Column(Text, nullable=False)
    normalized_text = Column(Text, nullable=False)
    matched_text = Column(String(255), nullable=True)
    # 有效提交的判重键（is_valid=1 时等于 matched_text，否则为 NULL）：
    # 用普通唯一索引 (game_id, valid_text_key) 兼容 MySQL 与 SQLite（MySQL 无部分唯一索引；唯一索引允许多个 NULL）。
    valid_text_key = Column(String(255), nullable=True)
    turn_number = Column(Integer, nullable=False)
    submitted_at = Column(DateTime, nullable=False, default=utcnow)
    is_valid = Column(Boolean, nullable=False, default=False)
    error_type = Column(String(24), nullable=True)
    request_id = Column(String(64), nullable=False)

    game = relationship("Game", back_populates="moves")
    player = relationship("User")
    poem_line = relationship("PoemLine", foreign_keys=[poem_line_id])

    __table_args__ = (
        UniqueConstraint("game_id", "request_id", name="uq_game_moves_game_request"),
        Index("uq_game_moves_valid_text", "game_id", "valid_text_key", unique=True),
        Index("ix_game_moves_game_id", "game_id"),
        Index("ix_game_moves_player_id", "player_id"),
    )
