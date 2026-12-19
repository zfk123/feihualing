from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import relationship

from app.extensions import db
from app.models.enums import QualityFlag, VerificationStatus
from app.utils.clock import utcnow


class Poem(db.Model):
    __tablename__ = "poems"

    id = Column(Integer, primary_key=True)
    title = Column(String(255), nullable=False)
    author = Column(String(120), nullable=False)
    dynasty = Column(String(30), nullable=False)
    # 长文（如蒙学/古文合集整卷）正文可超过 MySQL TEXT 64KB 上限，MySQL 使用 MEDIUMTEXT（16MB）
    content = Column(Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=False)
    genre = Column(String(30), nullable=False)
    normalized_content = Column(Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=False)
    source = Column(String(255), nullable=False)
    content_hash = Column(String(64), nullable=False)
    quality_flag = Column(String(16), nullable=False, default=QualityFlag.OK.value)
    quality_note = Column(Text, nullable=True)
    # 用户投稿作品的创建者；导入的系统作品为 NULL。无数据库外键（与 SQLite 轻量迁移保持一致）。
    created_by_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    lines = relationship(
        "PoemLine", back_populates="poem", cascade="all, delete-orphan",
        order_by="PoemLine.line_index",
    )
    sources = relationship("PoemSource", back_populates="poem", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("title", "author", "content_hash", name="uq_poems_title_author_hash"),
        Index("ix_poems_title", "title"),
        Index("ix_poems_author", "author"),
        Index("ix_poems_dynasty", "dynasty"),
        Index("ix_poems_content_hash", "content_hash"),
        Index("ix_poems_created_by_id", "created_by_id"),
    )


class PoemLine(db.Model):
    __tablename__ = "poem_lines"

    id = Column(Integer, primary_key=True)
    poem_id = Column(Integer, ForeignKey("poems.id", ondelete="CASCADE"), nullable=False)
    line_index = Column(Integer, nullable=False)
    original_text = Column(Text, nullable=False)
    normalized_text = Column(Text, nullable=False)
    match_text = Column(String(255), nullable=False)

    poem = relationship("Poem", back_populates="lines")

    __table_args__ = (
        UniqueConstraint("poem_id", "line_index", name="uq_poem_lines_poem_index"),
        Index("ix_poem_lines_match_text", "match_text"),
        # 覆盖索引：按诗句 ID 快速反查所属作品，加速按令字筛选作品
        Index("ix_poem_lines_id_poem", "id", "poem_id"),
    )


class PoemSource(db.Model):
    __tablename__ = "poem_sources"

    id = Column(Integer, primary_key=True)
    poem_id = Column(Integer, ForeignKey("poems.id", ondelete="CASCADE"), nullable=False)
    source_name = Column(String(100), nullable=False)
    source_url = Column(String(500), nullable=False)
    source_type = Column(String(50), nullable=False)
    source_version = Column(String(100), nullable=True)
    source_revision = Column(String(100), nullable=True)
    license = Column(String(255), nullable=True)
    base_edition = Column(String(255), nullable=True)
    verification_status = Column(String(16), nullable=False, default=VerificationStatus.UNVERIFIED.value)
    verification_note = Column(Text, nullable=True)
    fetched_at = Column(DateTime, nullable=False, default=utcnow)
    verified_at = Column(DateTime, nullable=True)

    poem = relationship("Poem", back_populates="sources")

    __table_args__ = (
        UniqueConstraint("poem_id", "source_name", "source_url", name="uq_poem_sources_poem_source"),
        Index("ix_poem_sources_verification_status", "verification_status"),
    )


class Keyword(db.Model):
    __tablename__ = "keywords"

    id = Column(Integer, primary_key=True)
    character = Column(String(4), nullable=False, unique=True)
    line_count = Column(Integer, nullable=False, default=0)
    is_playable = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        Index("ix_keywords_is_playable", "is_playable"),
        Index("ix_keywords_line_count", "line_count"),
    )


class PoemLineKeyword(db.Model):
    __tablename__ = "poem_line_keywords"

    id = Column(Integer, primary_key=True)
    poem_line_id = Column(Integer, ForeignKey("poem_lines.id", ondelete="CASCADE"), nullable=False)
    keyword_id = Column(Integer, ForeignKey("keywords.id"), nullable=False)

    __table_args__ = (
        UniqueConstraint("poem_line_id", "keyword_id", name="uq_plk_line_keyword"),
        # 覆盖索引：按令字统计/随机抽样诗句时不回表读取 poem_line_id
        Index("ix_plk_keyword_id", "keyword_id", "poem_line_id"),
    )
