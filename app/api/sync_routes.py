"""
Sync API endpoints — manual trigger and status.
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session, get_db
from app.models.db import Firm, SyncLog
from app.models.schemas import SyncLogResponse, SyncTriggerResponse
from app.sync.engine import SyncAlreadyRunningError, SyncEngine

router = APIRouter(prefix="/api/v1/sync", tags=["sync"])


async def _run_sync_background(firm_id: uuid.UUID) -> None:
    """Background task wrapper — creates its own session."""
    async with async_session() as db:
        engine = SyncEngine(db)
        try:
            await engine.run_sync(firm_id, trigger="manual")
        except SyncAlreadyRunningError:
            pass
        except Exception as e:
            import logging
            logging.getLogger(__name__).error("Manual sync failed: %s", e)


@router.post("/trigger/{firm_id}", response_model=SyncTriggerResponse, status_code=202)
async def trigger_sync(
    firm_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Manually trigger a sync for a firm. Returns 202 immediately —
    the sync runs asynchronously in the background.
    """
    result = await db.execute(select(Firm).where(Firm.id == firm_id))
    firm = result.scalar_one_or_none()
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found")

    # Check for running sync
    running = await db.execute(
        select(SyncLog)
        .where(SyncLog.firm_id == firm_id, SyncLog.status == "running")
        .limit(1)
    )
    if running.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Sync already running for this firm")

    # Create a placeholder sync_log so we can return its ID
    sync_log = SyncLog(firm_id=firm_id, trigger="manual", status="pending")
    db.add(sync_log)
    await db.commit()
    await db.refresh(sync_log)

    background_tasks.add_task(_run_sync_background, firm_id)

    return SyncTriggerResponse(
        message="Sync triggered",
        sync_log_id=sync_log.id,
        firm_id=firm_id,
    )


@router.get("/status/{firm_id}", response_model=list[SyncLogResponse])
async def sync_status(
    firm_id: uuid.UUID,
    limit: int = 10,
    db: AsyncSession = Depends(get_db),
):
    """Return recent sync runs for a firm, newest first."""
    result = await db.execute(
        select(SyncLog)
        .where(SyncLog.firm_id == firm_id)
        .order_by(SyncLog.started_at.desc())
        .limit(limit)
    )
    return result.scalars().all()
