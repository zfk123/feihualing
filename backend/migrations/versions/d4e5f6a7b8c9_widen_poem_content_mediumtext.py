"""mysql compatibility: use MEDIUMTEXT for long poem content

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-18

说明：导入 chinese-poetry 全部数据后，部分整卷/长篇作品（如《文字蒙求》《詩三百三首》）
正文超过 MySQL TEXT 的 65535 字节上限（最长约 25,468 字符、UTF-8 约 7.2 万字节）。
将 poems.content / poems.normalized_content 在 MySQL 中放宽为 MEDIUMTEXT（16MB）；
SQLite 的 TEXT 本身不限长度，无需重建表。
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMTEXT


# revision identifiers, used by Alembic.
revision = 'd4e5f6a7b8c9'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.alter_column(
            "poems",
            "content",
            existing_type=sa.Text(),
            type_=MEDIUMTEXT(),
            existing_nullable=False,
        )
        op.alter_column(
            "poems",
            "normalized_content",
            existing_type=sa.Text(),
            type_=MEDIUMTEXT(),
            existing_nullable=False,
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name in ("mysql", "mariadb"):
        op.alter_column(
            "poems",
            "normalized_content",
            existing_type=MEDIUMTEXT(),
            type_=sa.Text(),
            existing_nullable=False,
        )
        op.alter_column(
            "poems",
            "content",
            existing_type=MEDIUMTEXT(),
            type_=sa.Text(),
            existing_nullable=False,
        )
