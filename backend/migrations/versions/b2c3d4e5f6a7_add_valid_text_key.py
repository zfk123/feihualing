"""mysql compatibility: game_moves.valid_text_key replaces SQLite partial unique index

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-17

说明：SQLite 部分唯一索引（WHERE is_valid = 1）在 MySQL 中不受支持。
改为普通列 valid_text_key（有效提交写入 matched_text，无效提交为 NULL）并建立
跨方言唯一索引 (game_id, valid_text_key)；唯一索引允许多个 NULL，语义与原部分索引一致。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b2c3d4e5f6a7'
down_revision = 'a1b2c3d4e5f6'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("game_moves", sa.Column("valid_text_key", sa.String(length=255), nullable=True))
    op.execute("UPDATE game_moves SET valid_text_key = matched_text WHERE is_valid = 1")
    op.drop_index("uq_game_moves_valid_text", table_name="game_moves")
    op.create_index(
        "uq_game_moves_valid_text",
        "game_moves",
        ["game_id", "valid_text_key"],
        unique=True,
    )


def downgrade():
    op.drop_index("uq_game_moves_valid_text", table_name="game_moves")
    op.create_index(
        "uq_game_moves_valid_text",
        "game_moves",
        ["game_id", "matched_text"],
        unique=True,
        sqlite_where=sa.text("is_valid = 1"),
    )
    op.drop_column("game_moves", "valid_text_key")
