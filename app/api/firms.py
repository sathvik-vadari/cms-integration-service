"""
Firm management endpoints — CRUD + field map configuration.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.db import Firm
from app.models.schemas import FirmCreate, FirmResponse
from app.sync.scheduler import schedule_firm, unschedule_firm

router = APIRouter(prefix="/api/v1/firms", tags=["firms"])


@router.get("/", response_model=list[FirmResponse])
async def list_firms(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Firm).order_by(Firm.created_at.desc()))
    return result.scalars().all()


@router.post("/", response_model=FirmResponse, status_code=201)
async def create_firm(body: FirmCreate, db: AsyncSession = Depends(get_db)):
    firm = Firm(**body.model_dump())
    db.add(firm)
    await db.commit()
    await db.refresh(firm)

    if firm.is_active and firm.credentials:
        await schedule_firm(firm.id, firm.sync_interval_minutes)

    return firm


@router.get("/{firm_id}", response_model=FirmResponse)
async def get_firm(firm_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Firm).where(Firm.id == firm_id))
    firm = result.scalar_one_or_none()
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found")
    return firm


@router.put("/{firm_id}/field-map", response_model=FirmResponse)
async def update_field_map(
    firm_id: uuid.UUID,
    field_map: dict,
    db: AsyncSession = Depends(get_db),
):
    """Update a firm's field mapping config. Takes effect on the next sync."""
    result = await db.execute(select(Firm).where(Firm.id == firm_id))
    firm = result.scalar_one_or_none()
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found")

    firm.field_map = field_map
    await db.commit()
    await db.refresh(firm)
    return firm


@router.delete("/{firm_id}", status_code=204)
async def delete_firm(firm_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Firm).where(Firm.id == firm_id))
    firm = result.scalar_one_or_none()
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found")

    await unschedule_firm(firm_id)
    await db.delete(firm)
    await db.commit()
