"""ResearchPage — a crawled, extracted page from a research run."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


class ResearchPage(Base, TimestampMixin):
    __tablename__ = "research_pages"
    __table_args__ = (Index("uq_research_pages_run_url", "run_id", "url", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_runs.id"), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    status_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Which research agent discovered this page (nullable for legacy rows).
    agent_key: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    #: Outgoing links captured while crawling, so a resumed pool can rebuild
    #: its dependency graph from PostgreSQL instead of in-memory state.
    links_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
