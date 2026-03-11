"""
Case Lookup API — the endpoint voice agents call at runtime.

Two-stage fuzzy matching:

STAGE 1 — PostgreSQL trigram index (fast candidate retrieval):
  Uses pg_trgm's similarity() function with a GIN index on client_name.
  This retrieves the top 10 candidates with trigram similarity > 0.25.
  The threshold is deliberately low because voice transcription produces
  heavily distorted input ("Jon Carmike" for "Jonathan Carmichael").
  The GIN index makes this sub-10ms on tens of thousands of rows.

STAGE 2 — RapidFuzz reranking (accuracy on top-N):
  RapidFuzz's token_sort_ratio() normalizes word order before comparing.
  This means "Smith John" vs "John Smith" scores 100, not penalized.
  Standard trigram similarity penalizes word-order differences.
  We only run RapidFuzz on the 10 candidates from Stage 1, not the
  full table — this keeps total latency under 15ms.

Why not Elasticsearch?
  For case-name fuzzy matching on <100k rows per firm, pg_trgm with
  a GIN index delivers equivalent quality. Adding Elasticsearch means
  another service to deploy, index, and keep in sync. For this use case,
  Postgres alone is sufficient.
"""

import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from rapidfuzz import fuzz
from sqlalchemy import func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.db import Case
from app.models.schemas import CaseResult, LookupResponse

router = APIRouter(prefix="/api/v1/cases", tags=["cases"])

TRIGRAM_THRESHOLD = 0.25
STAGE1_LIMIT = 10


@router.get("/lookup", response_model=LookupResponse)
async def lookup_by_name(
    name: str = Query(..., min_length=1, description="Client name (possibly noisy from voice)"),
    firm_id: uuid.UUID = Query(..., description="Firm to search within"),
    limit: int = Query(5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    start = time.perf_counter()

    # Stage 1: PostgreSQL trigram retrieval
    stmt = (
        text("""
            SELECT id, client_name, case_number, status, practice_area,
                   assigned_attorney, phone, email, date_opened, date_closed,
                   extra_fields,
                   similarity(client_name, :query) AS trgm_score
            FROM cases
            WHERE firm_id = CAST(:firm_id AS uuid)
              AND similarity(client_name, :query) > :threshold
            ORDER BY trgm_score DESC
            LIMIT :stage_limit
        """)
        .bindparams(
            query=name,
            firm_id=str(firm_id),
            threshold=TRIGRAM_THRESHOLD,
            stage_limit=STAGE1_LIMIT,
        )
    )

    result = await db.execute(stmt)
    candidates = result.mappings().all()

    if not candidates:
        elapsed = (time.perf_counter() - start) * 1000
        return LookupResponse(
            query=name, firm_id=firm_id, results=[], latency_ms=round(elapsed, 2)
        )

    # Stage 2: RapidFuzz reranking
    scored = []
    for row in candidates:
        rapidfuzz_score = fuzz.token_sort_ratio(name.lower(), row["client_name"].lower())
        scored.append((row, rapidfuzz_score))

    scored.sort(key=lambda x: x[1], reverse=True)
    top = scored[:limit]

    results = [
        CaseResult(
            case_id=row["id"],
            client_name=row["client_name"],
            case_number=row["case_number"],
            status=row["status"],
            practice_area=row["practice_area"],
            assigned_attorney=row["assigned_attorney"],
            phone=row["phone"],
            email=row["email"],
            date_opened=row["date_opened"],
            date_closed=row["date_closed"],
            extra_fields=row.get("extra_fields", {}),
            match_score=round(score, 1),
        )
        for row, score in top
    ]

    elapsed = (time.perf_counter() - start) * 1000

    return LookupResponse(
        query=name,
        firm_id=firm_id,
        results=results,
        latency_ms=round(elapsed, 2),
    )
