from sqlalchemy import Column, DateTime, Integer, String, Text

from app.extensions import db
from app.utils.clock import utcnow


class ImportRun(db.Model):
    __tablename__ = "import_runs"

    id = Column(Integer, primary_key=True)
    dataset = Column(String(60), nullable=False)
    source_version = Column(String(100), nullable=True)
    status = Column(String(16), nullable=False, default="RUNNING")
    started_at = Column(DateTime, nullable=False, default=utcnow)
    finished_at = Column(DateTime, nullable=True)
    stats_json = Column(Text, nullable=True)
    note = Column(Text, nullable=True)
