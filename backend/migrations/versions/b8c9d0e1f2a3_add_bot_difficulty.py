"""add bot difficulty columns to game_rooms and games

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-22

说明：人机对战支持难度分级（EASY/NORMAL/HARD），等待房间记录房主邀请机器人时
选择的难度，对局表保存开局时的难度快照，供机器人作答上限判定与结果展示。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b8c9d0e1f2a3'
down_revision = 'a7b8c9d0e1f2'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("game_rooms", sa.Column("bot_difficulty", sa.String(length=10), nullable=True))
    op.add_column("games", sa.Column("bot_difficulty", sa.String(length=10), nullable=True))


def downgrade():
    op.drop_column("games", "bot_difficulty")
    op.drop_column("game_rooms", "bot_difficulty")
