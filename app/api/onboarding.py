"""
Onboarding API — LLM-assisted field mapping with HITL review.

Flow:
1. POST /sessions       — fetch CMS schema, call LLM, save proposals
2. GET  /sessions/{id}  — retrieve session with all proposals
3. PUT  /proposals/{id} — update human decision on a single proposal
4. POST /sessions/{id}/apply — validate and write to firms.field_map
"""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.db import (
    FieldMappingAudit,
    Firm,
    OnboardingProposal,
    OnboardingSession,
)
from app.models.schemas import (
    ApplySessionResponse,
    SessionResponse,
    StartSessionRequest,
    UpdateProposalRequest,
    ValidationErrorResponse,
)
from app.onboarding.auto_mapper import run_auto_mapper
from app.onboarding.validator import build_field_map, validate_proposals
from app.providers.registry import get_provider

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])


@router.get("/sessions/by-firm/{firm_id}", response_model=list[SessionResponse])
async def list_sessions_for_firm(
    firm_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """List all onboarding sessions for a firm, newest first."""
    result = await db.execute(
        select(OnboardingSession)
        .options(selectinload(OnboardingSession.proposals))
        .where(OnboardingSession.firm_id == firm_id)
        .order_by(OnboardingSession.created_at.desc())
    )
    return result.scalars().all()


@router.post("/sessions", response_model=SessionResponse, status_code=201)
async def start_session(
    body: StartSessionRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Start a new onboarding session. If an existing non-failed session
    already exists for this firm, return it instead of calling the LLM again.
    Pass force=true in the request body to force a fresh session.
    """
    result = await db.execute(select(Firm).where(Firm.id == body.firm_id))
    firm = result.scalar_one_or_none()
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found")

    if not body.force:
        existing = await db.execute(
            select(OnboardingSession)
            .options(selectinload(OnboardingSession.proposals))
            .where(
                OnboardingSession.firm_id == body.firm_id,
                OnboardingSession.status.in_(["completed", "in_progress"]),
            )
            .order_by(OnboardingSession.created_at.desc())
            .limit(1)
        )
        existing_session = existing.scalar_one_or_none()
        if existing_session:
            logger.info(
                "Reusing existing session %s for firm %s",
                existing_session.id,
                body.firm_id,
            )
            return existing_session

    provider = get_provider(firm.cms_provider)

    try:
        schema_payload = await provider.inspect_schema(firm.credentials)
    except Exception as e:
        logger.error("Schema inspection failed: %s", e)
        raise HTTPException(
            status_code=502, detail=f"Failed to inspect CMS schema: {e}"
        )

    if not schema_payload:
        raise HTTPException(
            status_code=422, detail="No fields found in CMS schema"
        )

    session = OnboardingSession(
        firm_id=body.firm_id,
        status="in_progress",
        schema_payload=schema_payload,
        created_by=body.created_by,
    )

    try:
        llm_result = run_auto_mapper(schema_payload)
    except ValueError as e:
        session.status = "failed"
        session.llm_raw_response = {"error": str(e)}
        db.add(session)
        await db.commit()
        await db.refresh(session)
        raise HTTPException(status_code=502, detail=f"LLM mapping failed: {e}")

    session.llm_model = llm_result.model
    session.llm_prompt_hash = llm_result.prompt_hash
    session.llm_tokens_used = llm_result.tokens_used
    session.llm_latency_ms = llm_result.latency_ms
    session.llm_raw_response = llm_result.raw_response

    schema_keys = {f["field_key"] for f in schema_payload}
    schema_lookup = {f["field_key"]: f for f in schema_payload}

    proposals = []
    for prop in llm_result.proposals:
        cms_key = prop.get("cms_field_key", "")
        if cms_key not in schema_keys:
            continue

        field_info = schema_lookup.get(cms_key, {})
        confidence = prop.get("confidence", "low")
        disposition = prop.get("disposition", "canonical")

        if disposition == "discard":
            default_decision = "discarded"
        elif confidence == "high":
            default_decision = "accepted"
        else:
            default_decision = "pending"

        proposals.append(
            OnboardingProposal(
                session_id=session.id,
                cms_field_key=cms_key,
                cms_field_label=field_info.get("label", cms_key),
                sample_values=field_info.get("samples", []),
                proposed_canonical=prop.get("proposed_canonical"),
                combine_with=prop.get("combine_with") or [],
                join_separator=prop.get("join_separator"),
                confidence=confidence,
                reason=prop.get("reason"),
                human_decision=default_decision,
            )
        )

    # Auto-discard parent object keys that conflict with more specific child keys.
    # e.g. if both "practice_area" and "practice_area.name" map to the same
    # canonical, the parent is an object (not a useful value) — discard it.
    canonical_map: dict[str, list[OnboardingProposal]] = {}
    for p in proposals:
        if p.proposed_canonical and p.human_decision not in ("discarded", "unmapped"):
            canonical_map.setdefault(p.proposed_canonical, []).append(p)

    for canonical, group in canonical_map.items():
        if len(group) > 1:
            for p in group:
                if any(
                    other.cms_field_key.startswith(p.cms_field_key + ".")
                    for other in group
                    if other is not p
                ):
                    p.human_decision = "discarded"
                    p.proposed_canonical = None

    session.proposals = proposals
    session.status = "completed"
    db.add(session)
    await db.commit()

    result = await db.execute(
        select(OnboardingSession)
        .options(selectinload(OnboardingSession.proposals))
        .where(OnboardingSession.id == session.id)
    )
    session = result.scalar_one()

    return session


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(OnboardingSession)
        .options(selectinload(OnboardingSession.proposals))
        .where(OnboardingSession.id == session_id)
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.put("/proposals/{proposal_id}", response_model=dict)
async def update_proposal(
    proposal_id: uuid.UUID,
    body: UpdateProposalRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update a human decision on a single proposal."""
    valid_decisions = {"accepted", "overridden", "unmapped", "discarded", "pending"}
    if body.human_decision not in valid_decisions:
        raise HTTPException(
            status_code=400,
            detail=f"human_decision must be one of {valid_decisions}",
        )

    result = await db.execute(
        select(OnboardingProposal).where(OnboardingProposal.id == proposal_id)
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")

    proposal.human_decision = body.human_decision
    proposal.human_override_canonical = body.human_override_canonical
    if body.combine_with is not None:
        proposal.combine_with = body.combine_with
        proposal.join_separator = body.join_separator or " "
    await db.commit()

    return {"message": "Proposal updated", "proposal_id": str(proposal_id)}


@router.post("/sessions/{session_id}/apply")
async def apply_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Validate all proposals and apply the resulting field_map to the firm."""
    result = await db.execute(
        select(OnboardingSession)
        .options(selectinload(OnboardingSession.proposals))
        .where(OnboardingSession.id == session_id)
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    errors = validate_proposals(session.proposals)
    if errors:
        raise HTTPException(
            status_code=422,
            detail={"message": "Validation failed", "errors": errors},
        )

    new_field_map = build_field_map(session.proposals)

    result = await db.execute(select(Firm).where(Firm.id == session.firm_id))
    firm = result.scalar_one()

    old_field_map = dict(firm.field_map) if firm.field_map else {}

    diff = _compute_diff(old_field_map, new_field_map)

    audit = FieldMappingAudit(
        firm_id=firm.id,
        session_id=session.id,
        change_type="onboarding",
        field_map_before=old_field_map,
        field_map_after=new_field_map,
        diff=diff,
        changed_by=session.created_by,
    )
    db.add(audit)

    firm.field_map = new_field_map
    await db.commit()

    return ApplySessionResponse(
        message="Field mapping applied successfully",
        firm_id=firm.id,
        field_map=new_field_map,
    )


def _compute_diff(before: dict, after: dict) -> dict:
    """Simple diff: keys added, removed, and changed."""
    diff: dict = {"added": {}, "removed": {}, "changed": {}}
    all_keys = set(list(before.keys()) + list(after.keys()))
    for key in all_keys:
        if key not in before:
            diff["added"][key] = after[key]
        elif key not in after:
            diff["removed"][key] = before[key]
        elif before[key] != after[key]:
            diff["changed"][key] = {"before": before[key], "after": after[key]}
    return diff
