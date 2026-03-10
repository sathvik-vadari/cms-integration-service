"""Canonical CaseRecord — the single shape voice agents consume."""

from datetime import date, datetime

from pydantic import BaseModel


class CaseRecord(BaseModel):
    """
    The canonical case record that our AI agents use at runtime.
    Every CMS provider's data gets normalized to this shape
    through the per-firm FieldMapper config.
    """

    client_name: str
    case_number: str | None = None
    status: str | None = None
    practice_area: str | None = None
    assigned_attorney: str | None = None
    phone: str | None = None
    email: str | None = None
    date_opened: date | None = None
    date_closed: date | None = None
    external_id: str
    raw_payload: dict | None = None
    synced_at: datetime | None = None
