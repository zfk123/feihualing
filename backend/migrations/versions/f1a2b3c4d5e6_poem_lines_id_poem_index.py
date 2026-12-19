"""poem index optimization: covering (id, poem_id) index on poem_lines

Revision ID: f1a2b3c4d5e6
Revises: e5f6a7b8c9d0
Create Date: 2026-12-19

说明：诗词库按令字筛选作品时，需要把 poem_line_keywords 中的 poem_line_id 映射为
poem_id。原查询回表读取 poem_lines 聚簇索引，在百万作品/千万诗句规模下随机 I/O
耗时约 10 秒。新增覆盖索引 (id, poem_id) 后，可仅扫描该窄索引完成令字 -> 作品
去重映射，配合 poem_line_keywords 覆盖索引显著加速按令字检索。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f1a2b3c4d5e6'
down_revision = 'e5f6a7b8c9d0'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_poem_lines_id_poem", "poem_lines", ["id", "poem_id"])


def downgrade():
    op.drop_index("ix_poem_lines_id_poem", table_name="poem_lines")
