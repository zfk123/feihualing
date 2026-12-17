"""mysql compatibility: widen poem_lines.match_text length

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-17

说明：SQLite 不校验 VARCHAR 长度，历史数据中存在超过 80 字符的 match_text
（最长 123 字符）；MySQL 严格模式下会拒绝写入，因此放宽到 255。
SQLite 本身不限制 VARCHAR 长度，无需重建大表。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.alter_column(
            "poem_lines",
            "match_text",
            existing_type=sa.String(length=80),
            type_=sa.String(length=255),
            existing_nullable=False,
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.alter_column(
            "poem_lines",
            "match_text",
            existing_type=sa.String(length=255),
            type_=sa.String(length=80),
            existing_nullable=False,
        )
