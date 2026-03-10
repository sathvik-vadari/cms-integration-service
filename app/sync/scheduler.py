"""
Sync Scheduler — APScheduler embedded in the FastAPI process.

WHY APScheduler instead of Celery:
- Celery requires Redis or RabbitMQ as a message broker. That's an extra
  service to deploy, monitor, and keep alive. For a service that runs
  one sync job per firm every 15 minutes, this is overkill.
- APScheduler's AsyncIOScheduler runs in the same event loop as FastAPI.
  No separate worker process. No broker. One `docker compose up` starts
  everything.

THE TRADE-OFF:
- If the FastAPI process crashes, in-flight jobs are lost (no persistent
  job queue). This is acceptable because:
  1. sync_log cursor checkpointing means the next run resumes from the
     last successful batch — no data loss
  2. The scheduler re-registers all jobs on startup from the DB
  3. For production scale, upgrading to Celery + Redis is straightforward:
     replace schedule_firm() calls with celery.send_task() — the SyncEngine
     itself doesn't change at all

HOW IT WORKS INTERNALLY:
- AsyncIOScheduler runs a background asyncio task that maintains a sorted
  list of upcoming job execution times (a min-heap)
- On each tick, it checks if any jobs are due, and if so, runs them as
  asyncio tasks in the same event loop
- IntervalTrigger fires every N minutes. Missed runs (e.g. after restart)
  are coalesced — it runs once immediately, not N times to catch up
- max_instances=1 prevents overlapping runs for the same firm if a sync
  takes longer than the interval
"""

import logging
import uuid

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session
from app.models.db import Firm
from app.sync.engine import SyncEngine

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _run_firm_sync(firm_id: str) -> None:
    """
    Job function called by APScheduler. Creates its own DB session
    because APScheduler jobs run outside the FastAPI request lifecycle.
    """
    async with async_session() as db:
        engine = SyncEngine(db)
        try:
            await engine.run_sync(uuid.UUID(firm_id), trigger="scheduled")
        except Exception as e:
            logger.error("Scheduled sync failed for firm %s: %s", firm_id, e)


async def schedule_firm(firm_id: uuid.UUID, interval_minutes: int) -> None:
    """Add or update a scheduled sync job for a firm."""
    job_id = f"sync_{firm_id}"
    if scheduler.get_job(job_id):
        scheduler.reschedule_job(job_id, trigger=IntervalTrigger(minutes=interval_minutes))
        logger.info("Rescheduled sync for firm %s every %d min", firm_id, interval_minutes)
    else:
        scheduler.add_job(
            _run_firm_sync,
            trigger=IntervalTrigger(minutes=interval_minutes),
            id=job_id,
            args=[str(firm_id)],
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
        logger.info("Scheduled sync for firm %s every %d min", firm_id, interval_minutes)


async def unschedule_firm(firm_id: uuid.UUID) -> None:
    """Remove a firm's scheduled sync job."""
    job_id = f"sync_{firm_id}"
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)
        logger.info("Unscheduled sync for firm %s", firm_id)


async def register_all_firms() -> None:
    """Load all active firms from DB and schedule their sync jobs. Called on startup."""
    async with async_session() as db:
        result = await db.execute(
            select(Firm).where(Firm.is_active.is_(True))
        )
        firms = result.scalars().all()
        for firm in firms:
            await schedule_firm(firm.id, firm.sync_interval_minutes)
        logger.info("Registered %d firm sync jobs on startup", len(firms))


async def start_scheduler() -> None:
    """Start the scheduler and register all existing firms."""
    await register_all_firms()
    scheduler.start()
    logger.info("Scheduler started")


async def stop_scheduler() -> None:
    """Gracefully shut down the scheduler."""
    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")
