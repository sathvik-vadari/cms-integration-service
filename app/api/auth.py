"""
Clio OAuth2 authorization endpoints.

Flow:
1. GET  /api/v1/auth/clio/authorize?firm_id=...  -> redirects to Clio login
2. Clio redirects back to GET /api/v1/auth/clio/callback?code=...&state=...
3. We exchange the code for access+refresh tokens and store them on the firm
"""

import uuid
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.db import Firm

router = APIRouter(prefix="/api/v1/auth/clio", tags=["auth"])


@router.get("/authorize")
async def authorize(firm_id: uuid.UUID = Query(...)):
    """
    Redirect the user to Clio's OAuth2 consent page.
    The firm_id is passed through the `state` parameter so we know
    which firm to store tokens for when Clio calls back.
    """
    params = {
        "response_type": "code",
        "client_id": settings.clio_client_id,
        "redirect_uri": settings.clio_redirect_uri,
        "state": str(firm_id),
    }
    clio_auth_url = f"{settings.clio_base_url}/oauth/authorize?{urlencode(params)}"
    return RedirectResponse(url=clio_auth_url)


@router.get("/callback")
async def callback(
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    """
    Clio redirects here after user consent. Exchange the one-time code
    for an access_token + refresh_token, then store on the firm.
    """
    firm_id = uuid.UUID(state)

    result = await db.execute(select(Firm).where(Firm.id == firm_id))
    firm = result.scalar_one_or_none()
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found")

    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            f"{settings.clio_base_url}/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.clio_redirect_uri,
                "client_id": settings.clio_client_id,
                "client_secret": settings.clio_client_secret,
            },
        )

    if token_response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Clio token exchange failed: {token_response.text}",
        )

    tokens = token_response.json()
    firm.credentials = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "token_type": tokens.get("token_type", "Bearer"),
    }
    await db.commit()

    return {"message": "Clio connected successfully", "firm_id": str(firm_id)}
