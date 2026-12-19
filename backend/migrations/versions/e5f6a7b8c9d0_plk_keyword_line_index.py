"""poem index optimization: covering (keyword_id, poem_line_id) index

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-18

说明：全量诗词（3.58M 诗句、20.5M 诗句-令字关联）导入后，机器人随机选句若按
keyword_id 关联全表并 ORDER BY RAND() 会因大量回表随机 I/O 耗时十余秒。
将 poem_line_keywords 的 keyword_id 索引扩展为覆盖索引 (keyword_id, poem_line_id)，
支持按令字快速统计与随机偏移抽样。

注意：MySQL 中 keyword_id 外键依赖 ix_plk_keyword_id 索引，不能先删旧索引；
需先建临时覆盖索引、再删旧索引、再重命名（SQLite 无此限制，直接重建）。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e5f6a7b8c9d0'
down_revision = 'd4e5f6a7b8c9'
branch_labels = None
depends_on = None

_TMP_INDEX = "ix_plk_keyword_id_tmp"


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.create_index(_TMP_INDEX, "poem_line_keywords", ["keyword_id", "poem_line_id"])
        op.drop_index("ix_plk_keyword_id", table_name="poem_line_keywords")
        op.execute(f"ALTER TABLE poem_line_keywords RENAME INDEX {_TMP_INDEX} TO ix_plk_keyword_id")
    else:
        op.drop_index("ix_plk_keyword_id", table_name="poem_line_keywords")
        op.create_index("ix_plk_keyword_id", "poem_line_keywords", ["keyword_id", "poem_line_id"])


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.create_index(_TMP_INDEX, "poem_line_keywords", ["keyword_id"])
        op.drop_index("ix_plk_keyword_id", table_name="poem_line_keywords")
        op.execute(f"ALTER TABLE poem_line_keywords RENAME INDEX {_TMP_INDEX} TO ix_plk_keyword_id")
    else:
        op.drop_index("ix_plk_keyword_id", table_name="poem_line_keywords")
        op.create_index("ix_plk_keyword_id", "poem_line_keywords", ["keyword_id"])
