"""Pydantic schemas for API request/response validation."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class FirmCreate(BaseModel):
    name: str
    cms_provider: str
    credentials: dict = {}
    field_map: dict = {}
    sync_interval_minutes: int = 15


class FirmResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    cms_provider: str
    is_active: bool
    sync_interval_minutes: int
    field_map: dict
    created_at: datetime
    updated_at: datetime


class CaseResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: uuid.UUID
    client_name: str
    case_number: str | None = None
    status: str | None = None
    practice_area: str | None = None
    assigned_attorney: str | None = None
    phone: str | None = None
    email: str | None = None
    date_opened: date | None = None
    date_closed: date | None = None
    match_score: float = 0.0


class LookupResponse(BaseModel):
    query: str
    firm_id: uuid.UUID
    results: list[CaseResult]
    latency_ms: float


class SyncTriggerResponse(BaseModel):
    message: str
    sync_log_id: uuid.UUID
    firm_id: uuid.UUID


class SyncLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    firm_id: uuid.UUID
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    records_fetched: int
    records_upserted: int
    records_failed: int
    error_message: str | None = None
