"""poem index optimization: ngram FULLTEXT index for poem search

Revision ID: a7b8c9d0e1f2
Revises: f1a2b3c4d5e6
Create Date: 2026-12-19

说明：诗词库作品检索的 title/author/content/q 条件原来使用前导通配符 LIKE
'%关键词%'，在百万作品规模下需要全表扫描 MEDIUMTEXT，单次搜索常超过 10 秒甚至
触发前端 15 秒超时。MySQL 侧新增 ngram 全文索引覆盖 (title, author, content)，
长度 >= 2 的纯汉字关键词使用 MATCH ... AGAINST('"关键词"' IN BOOLEAN MODE)
先通过全文索引缩小候选集，再保留原有 LIKE 条件做精确校验，语义保持一致。
SQLite 测试/离线库不使用全文索引，仍走原 LIKE 路径。
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'a7b8c9d0e1f2'
down_revision = 'f1a2b3c4d5e6'
branch_labels = None
depends_on = None

_INDEX_NAME = "ft_poems_search"


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.execute(
            f"ALTER TABLE poems ADD FULLTEXT INDEX {_INDEX_NAME} "
            "(title, author, content) WITH PARSER ngram"
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.execute(f"ALTER TABLE poems DROP INDEX {_INDEX_NAME}")
