"""
Auth endpoints for CMS providers.

Clio (OAuth2 authorization code flow):
  1. GET  /api/v1/auth/clio/authorize?firm_id=...  -> redirects to Clio login
  2. Clio redirects back to GET /api/v1/auth/clio/callback?code=...&state=...
  3. Exchange the code for access+refresh tokens and store on the firm.

Filevine (Personal Access Token flow):
  POST /api/v1/auth/filevine/connect
  Body: { firm_id, client_id, client_secret, pat, gateway_url? }
  Exchanges the PAT for a bearer token, resolves org_id + user_id,
  and persists the full credentials dict to the firm.
"""

import uuid
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.db import Firm

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/clio/authorize")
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


@router.get("/clio/callback")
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


# ---------------------------------------------------------------------------
# Filevine — Personal Access Token connect
# ---------------------------------------------------------------------------

class FilevineConnectRequest(BaseModel):
    firm_id: uuid.UUID
    client_id: str
    client_secret: str
    pat: str
    gateway_url: str | None = None  # overrides FILEVINE_GATEWAY_URL if set


_FV_SCOPES = (
    "fv.api.gateway.access fv.auth.tenant.read "
    "filevine.v2.api.* openid email tenant offline_access"
)


@router.post("/filevine/connect")
async def filevine_connect(
    body: FilevineConnectRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Exchange a Filevine Personal Access Token for a bearer token, resolve
    the org_id and user_id, then persist the full credentials to the firm.

    The firm must already exist (create it first via POST /api/v1/firms/).
    After this call succeeds the firm is ready to sync — no separate OAuth
    redirect needed.
    """
    result = await db.execute(select(Firm).where(Firm.id == body.firm_id))
    firm = result.scalar_one_or_none()
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found")
    if firm.cms_provider != "filevine":
        raise HTTPException(
            status_code=400,
            detail=f"Firm uses provider '{firm.cms_provider}', not 'filevine'",
        )

    identity_url = settings.filevine_identity_url
    gateway_url = body.gateway_url or settings.filevine_gateway_url

    async with httpx.AsyncClient(timeout=20.0) as client:
        # Step 1 — exchange PAT for bearer token
        token_resp = await client.post(
            f"{identity_url}/connect/token",
            content=(
                f"grant_type=personal_access_token"
                f"&client_id={body.client_id}"
                f"&client_secret={body.client_secret}"
                f"&token={body.pat}"
                f"&scope={_FV_SCOPES.replace(' ', '+')}"
            ),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Filevine token exchange failed: {token_resp.text}",
            )
        token_data = token_resp.json()
        access_token = token_data["access_token"]
        expires_in = int(token_data.get("expires_in", 3600))

        # Step 2 — resolve org_id and user_id
        org_resp = await client.post(
            f"{gateway_url}/fv-app/v2/utils/GetUserOrgsWithToken",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
        )
        if org_resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Filevine org resolution failed: {org_resp.text}",
            )
        org_data = org_resp.json()

    user = org_data.get("User", {})
    orgs = org_data.get("Orgs", [])
    if not orgs:
        raise HTTPException(
            status_code=502,
            detail="No Filevine orgs returned for these credentials",
        )

    user_id = (
        user.get("UserId", {}).get("Native")
        or user.get("userId", {}).get("native")
        or str(user.get("userId", ""))
    )
    org_id = str(orgs[0].get("OrgId") or orgs[0].get("orgId", ""))

    if not user_id or not org_id:
        raise HTTPException(
            status_code=502,
            detail=f"Could not parse org/user from Filevine response: {org_data}",
        )

    expires_at = datetime.fromtimestamp(
        datetime.now(timezone.utc).timestamp() + expires_in, tz=timezone.utc
    ).isoformat()

    firm.credentials = {
        "client_id": body.client_id,
        "client_secret": body.client_secret,
        "pat": body.pat,
        "gateway_url": gateway_url,
        "access_token": access_token,
        "expires_at": expires_at,
        "org_id": org_id,
        "user_id": user_id,
    }
    await db.commit()

    return {
        "message": "Filevine connected successfully",
        "firm_id": str(body.firm_id),
        "org_id": org_id,
        "user_id": user_id,
        "org_name": orgs[0].get("Name", ""),
        "expires_in": expires_in,
    }
