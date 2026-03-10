"""
FastAPI application entry point.

Uses the lifespan context manager to start/stop the APScheduler.
The scheduler runs in the same process as FastAPI — no separate worker needed.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import auth, case_lookup, firms, health, sync_routes
from app.sync.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan hook.
    On startup: register all active firms' sync schedules and start APScheduler.
    On shutdown: gracefully stop the scheduler.
    """
    await start_scheduler()
    yield
    await stop_scheduler()


app = FastAPI(
    title="CMS Integration Service",
    description="Unified Case Management System Integration for HelloCounsel.ai",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(firms.router)
app.include_router(case_lookup.router)
app.include_router(sync_routes.router)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
