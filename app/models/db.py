"""
SQLAlchemy ORM models for the CMS Integration Service.

Three core tables:
- firms:    one row per law firm, holds credentials + field mapping config
- cases:    canonical case store, one row per case per firm, trigram-indexed
- sync_log: audit trail of every sync run with cursor state for resume
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Firm(Base):
    __tablename__ = "firms"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    cms_provider: Mapped[str] = mapped_column(String(50), nullable=False)
    credentials: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    field_map: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sync_interval_minutes: Mapped[int] = mapped_column(Integer, default=15)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    cases: Mapped[list["Case"]] = relationship(back_populates="firm", cascade="all, delete-orphan")
    sync_logs: Mapped[list["SyncLog"]] = relationship(back_populates="firm")


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        UniqueConstraint("firm_id", "external_id", name="uq_firm_external_id"),
        Index(
            "idx_cases_client_name_trgm",
            "client_name",
            postgresql_using="gin",
            postgresql_ops={"client_name": "gin_trgm_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    firm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("firms.id", ondelete="CASCADE"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)

    client_name: Mapped[str] = mapped_column(Text, nullable=False)
    case_number: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str | None] = mapped_column(String(100))
    practice_area: Mapped[str | None] = mapped_column(String(255))
    assigned_attorney: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    date_opened: Mapped[date | None] = mapped_column(Date)
    date_closed: Mapped[date | None] = mapped_column(Date)

    raw_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    etag: Mapped[str | None] = mapped_column(String(255))
    sync_log_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sync_log.id")
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    firm: Mapped["Firm"] = relationship(back_populates="cases")


class SyncLog(Base):
    """
    Combined sync state + job log. Each row is one sync run.
    The most recent row per firm doubles as current sync state.
    cursor_state preserves the pagination cursor for crash-resume.
    """

    __tablename__ = "sync_log"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    firm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("firms.id", ondelete="CASCADE"), nullable=False
    )
    trigger: Mapped[str] = mapped_column(String(50), default="scheduled")
    status: Mapped[str] = mapped_column(String(50), default="running")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    records_fetched: Mapped[int] = mapped_column(Integer, default=0)
    records_upserted: Mapped[int] = mapped_column(Integer, default=0)
    records_failed: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    cursor_state: Mapped[dict | None] = mapped_column(JSONB)

    firm: Mapped["Firm"] = relationship(back_populates="sync_logs")
