"""poem management: poems.created_by_id owner column

Revision ID: e5b7c9d1a2f3
Revises: c8a1f0d2e3b4
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e5b7c9d1a2f3'
down_revision = 'c8a1f0d2e3b4'
branch_labels = None
depends_on = None


def upgrade():
    # 用户投稿作品的创建者；系统导入作品保持 NULL。
    # 采用轻量 ADD COLUMN（不重建 9 万行 poems 表），与 users.is_bot / games.room_id 迁移策略一致。
    op.add_column("poems", sa.Column("created_by_id", sa.Integer(), nullable=True))
    op.create_index("ix_poems_created_by_id", "poems", ["created_by_id"])


def downgrade():
    op.drop_index("ix_poems_created_by_id", table_name="poems")
    op.drop_column("poems", "created_by_id")
