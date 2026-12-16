"""add users.is_bot

Revision ID: 4b36355cd1e0
Revises: 3efed27f63b5
Create Date: 2026-12-16 15:09:07.666514

说明：SQLite 上 users 被多张表外键引用，batch 重建表会被外键约束拒绝；
带 server_default 的简单 ADD COLUMN 无需重建表（保留全部既有用户数据）。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '4b36355cd1e0'
down_revision = '3efed27f63b5'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'users',
        sa.Column('is_bot', sa.Boolean(), server_default=sa.text('0'), nullable=False),
    )


def downgrade():
    op.drop_column('users', 'is_bot')
