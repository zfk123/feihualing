"""user avatar: users.avatar_filename

Revision ID: a1b2c3d4e5f6
Revises: e5b7c9d1a2f3
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = 'e5b7c9d1a2f3'
branch_labels = None
depends_on = None


def upgrade():
    # 自定义头像文件名；NULL 表示使用按用户名自动生成的默认头像
    op.add_column("users", sa.Column("avatar_filename", sa.String(length=255), nullable=True))


def downgrade():
    op.drop_column("users", "avatar_filename")
