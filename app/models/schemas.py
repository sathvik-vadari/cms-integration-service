"""Pydantic schemas for API request/response validation."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, model_validator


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
    has_credentials: bool = False
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="wrap")
    @classmethod
    def _compute_has_credentials(cls, data, handler):
        obj = handler(data)
        creds = getattr(data, "credentials", None) or {}
        obj.has_credentials = bool(creds.get("access_token") or creds.get("api_key"))
        return obj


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
    extra_fields: dict = {}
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


# --- Onboarding Schemas ---


class StartSessionRequest(BaseModel):
    firm_id: uuid.UUID
    created_by: str = "onboarding_user"
    force: bool = False


class ProposalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cms_field_key: str
    cms_field_label: str | None = None
    sample_values: dict | list | None = None
    proposed_canonical: str | None = None
    combine_with: dict | list | None = None
    join_separator: str | None = None
    confidence: str
    reason: str | None = None
    human_decision: str
    human_override_canonical: str | None = None


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    firm_id: uuid.UUID
    status: str
    llm_model: str | None = None
    llm_tokens_used: int | None = None
    llm_latency_ms: int | None = None
    created_by: str | None = None
    created_at: datetime
    proposals: list[ProposalResponse] = []


class UpdateProposalRequest(BaseModel):
    human_decision: str
    human_override_canonical: str | None = None
    combine_with: list[str] | None = None
    join_separator: str | None = None


class ApplySessionResponse(BaseModel):
    message: str
    firm_id: uuid.UUID
    field_map: dict
    validation_errors: list[str] = []


class ValidationErrorResponse(BaseModel):
    errors: list[str]
