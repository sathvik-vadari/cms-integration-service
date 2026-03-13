"""
Filevine CMS Provider — supports both the real Filevine gateway API and the
in-process mock server.

## Credential shapes

Mock firm (no real account needed):
    { "access_token": "mock-filevine-access-token",
      "refresh_token": "mock-filevine-refresh-token" }

Live firm (real Filevine account):
    {
        "client_id":     "<from Filevine → Settings → Access Tokens → Client Secret tab>",
        "client_secret": "<same>",
        "pat":           "<Personal Access Token generated in Filevine>",
        "gateway_url":   "<optional override, defaults to FILEVINE_GATEWAY_URL>",
        # fields below are populated automatically after the first auth exchange:
        "access_token":  "<bearer token, cached, refreshed before expiry>",
        "expires_at":    "<ISO-8601 UTC expiry>",
        "org_id":        "<integer org id>",
        "user_id":       "<native user id string>",
    }

## Live auth flow  (Filevine gateway v2, documented August 2024+)

1.  POST https://identity.filevine.com/connect/token
      Content-Type: application/x-www-form-urlencoded
      grant_type=personal_access_token
      &client_id=...&client_secret=...&token=<PAT>
      &scope=fv.api.gateway.access fv.auth.tenant.read filevine.v2.api.* openid email tenant offline_access
    → { access_token, expires_in, token_type, scope }

2.  POST {gateway_url}/fv-app/v2/utils/GetUserOrgsWithToken
      Authorization: Bearer <access_token>
    → { User: { UserId: { Native, Partner } }, Orgs: [{ OrgId, Name }] }

3.  All project requests:
      GET  {gateway_url}/fv-app/v2/core/projects
      Authorization: Bearer <access_token>
      x-fv-orgid:   <OrgId>
      x-fv-userid:  <UserId.Native>
      ?updatedAfter=<ISO>&nextCursor=<cursor>&limit=100

## Live vs mock routing

Provider checks whether credentials contain "pat" + "client_id".
If yes → live API.  If no → mock server (FILEVINE_BASE_URL).

The response envelope is identical for both:
  { items: [...], nextCursor: str | null, hasMore: bool }
so FieldMapper config works without changes.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import AsyncIterator

import httpx

from app.config import settings
from app.providers.base import BaseProvider

logger = logging.getLogger(__name__)

MAX_RETRIES = 5
BACKOFF_BASE = 1

# Scopes required by the Filevine gateway
_LIVE_SCOPES = (
    "fv.api.gateway.access fv.auth.tenant.read "
    "filevine.v2.api.* openid email tenant offline_access"
)


def _is_live(credentials: dict) -> bool:
    """True when credentials are for the real Filevine API (not mock)."""
    return bool(credentials.get("client_id") and credentials.get("pat"))


class FilevineProvider(BaseProvider):
    @property
    def provider_name(self) -> str:
        return "filevine"

    # ------------------------------------------------------------------ #
    # BaseProvider interface                                               #
    # ------------------------------------------------------------------ #

    async def fetch_cases(
        self,
        credentials: dict,
        since: datetime | None = None,
        cursor: str | None = None,
    ) -> AsyncIterator[tuple[list[dict], str | None]]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if _is_live(credentials):
                await self._ensure_live_token(client, credentials)
                base_url, headers = self._live_request_config(credentials)
                since_param = "updatedAfter"
            else:
                base_url = f"{settings.filevine_base_url}/mock/filevine/core/projects"
                headers = {"Authorization": f"Bearer {credentials.get('access_token', '')}"}
                since_param = "updated_after"

            params: dict = {"limit": 100}
            if since:
                params[since_param] = since.isoformat() + "Z"
            if cursor:
                params["nextCursor"] = cursor

            while True:
                response = await self._request_with_retry(client, base_url, params, headers)

                if response.status_code == 401:
                    logger.info("Filevine 401 — refreshing token")
                    if _is_live(credentials):
                        await self._exchange_pat_token(client, credentials)
                        headers = self._live_request_config(credentials)[1]
                    else:
                        credentials["access_token"] = await self._mock_refresh(
                            client, credentials
                        )
                        headers = {"Authorization": f"Bearer {credentials['access_token']}"}
                    response = await self._request_with_retry(client, base_url, params, headers)

                response.raise_for_status()
                data = response.json()
                projects = data.get("items", [])
                next_cursor = data.get("nextCursor")
                has_more = data.get("hasMore", False)

                logger.info(
                    "Filevine fetch: %d projects, hasMore=%s, live=%s",
                    len(projects),
                    has_more,
                    _is_live(credentials),
                )

                yield projects, next_cursor if has_more else None

                if not has_more or not next_cursor:
                    break
                params["nextCursor"] = next_cursor

    async def inspect_schema(self, credentials: dict) -> list[dict]:
        """Fetch a sample page of projects and extract field metadata for LLM mapping."""
        async with httpx.AsyncClient(timeout=30.0) as client:
            if _is_live(credentials):
                await self._ensure_live_token(client, credentials)
                base_url, headers = self._live_request_config(credentials)
            else:
                base_url = f"{settings.filevine_base_url}/mock/filevine/core/projects"
                headers = {"Authorization": f"Bearer {credentials.get('access_token', '')}"}

            response = await client.get(base_url, headers=headers, params={"limit": 5})
            if response.status_code == 401 and _is_live(credentials):
                await self._exchange_pat_token(client, credentials)
                headers = self._live_request_config(credentials)[1]
                response = await client.get(base_url, headers=headers, params={"limit": 5})
            response.raise_for_status()
            projects = response.json().get("items", [])

        return self._extract_field_metadata(projects)

    async def health_check(self, credentials: dict) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                if _is_live(credentials):
                    await self._ensure_live_token(client, credentials)
                    base_url, headers = self._live_request_config(credentials)
                    resp = await client.get(
                        base_url, headers=headers, params={"limit": 1}
                    )
                    return resp.status_code == 200
                else:
                    resp = await client.post(
                        f"{settings.filevine_base_url}/mock/filevine/auth/token",
                        json={"client_id": "test", "client_secret": "test"},
                    )
                    return resp.status_code == 200
        except httpx.HTTPError:
            return False

    # ------------------------------------------------------------------ #
    # Live API helpers                                                     #
    # ------------------------------------------------------------------ #

    async def _ensure_live_token(
        self, client: httpx.AsyncClient, credentials: dict
    ) -> None:
        """Obtain or refresh the bearer token if absent / expired."""
        expires_at_str = credentials.get("expires_at")
        if expires_at_str:
            try:
                expires_at = datetime.fromisoformat(expires_at_str)
                # Refresh 60 s before expiry
                if datetime.now(timezone.utc).timestamp() < expires_at.timestamp() - 60:
                    return
            except ValueError:
                pass

        await self._exchange_pat_token(client, credentials)

    async def _exchange_pat_token(
        self, client: httpx.AsyncClient, credentials: dict
    ) -> None:
        """
        Exchange the PAT for a short-lived bearer token and resolve
        the org_id / user_id required for every subsequent request.

        Mutates *credentials* in place so the caller (SyncEngine) can
        persist the updated values back to firms.credentials.
        """
        identity_url = (
            credentials.get("identity_url")
            or settings.filevine_identity_url
        )
        token_endpoint = f"{identity_url}/connect/token"

        resp = await client.post(
            token_endpoint,
            content=(
                f"grant_type=personal_access_token"
                f"&client_id={credentials['client_id']}"
                f"&client_secret={credentials['client_secret']}"
                f"&token={credentials['pat']}"
                f"&scope={_LIVE_SCOPES.replace(' ', '+')}"
            ),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        token_data = resp.json()

        access_token = token_data["access_token"]
        expires_in = int(token_data.get("expires_in", 3600))
        expires_at = datetime.fromtimestamp(
            datetime.now(timezone.utc).timestamp() + expires_in, tz=timezone.utc
        )

        credentials["access_token"] = access_token
        credentials["expires_at"] = expires_at.isoformat()

        # Resolve org_id and user_id if not already cached
        if not credentials.get("org_id") or not credentials.get("user_id"):
            await self._resolve_org_user(client, credentials)

        logger.info(
            "Filevine live token obtained: org_id=%s user_id=%s expires_in=%ds",
            credentials.get("org_id"),
            credentials.get("user_id"),
            expires_in,
        )

    async def _resolve_org_user(
        self, client: httpx.AsyncClient, credentials: dict
    ) -> None:
        """
        Call GetUserOrgsWithToken to get the numeric orgId and native userId.

        The org_id and user_id are required as headers on every project request.
        We default to the first org returned (law firms typically have one).
        """
        gateway_url = credentials.get("gateway_url") or settings.filevine_gateway_url
        endpoint = f"{gateway_url}/fv-app/v2/utils/GetUserOrgsWithToken"

        resp = await client.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {credentials['access_token']}",
                "Content-Type": "application/json",
            },
        )
        resp.raise_for_status()
        data = resp.json()

        user = data.get("User", {})
        orgs = data.get("Orgs", [])

        user_id = (
            user.get("UserId", {}).get("Native")
            or user.get("userId", {}).get("native")
            or str(user.get("userId", ""))
        )
        org_id = (
            orgs[0].get("OrgId") or orgs[0].get("orgId") if orgs else None
        )

        if not user_id or not org_id:
            raise ValueError(
                f"Could not resolve Filevine org/user from GetUserOrgsWithToken response: {data}"
            )

        credentials["user_id"] = str(user_id)
        credentials["org_id"] = str(org_id)

    def _live_request_config(self, credentials: dict) -> tuple[str, dict]:
        """Return (projects_url, headers) for live API requests."""
        gateway_url = credentials.get("gateway_url") or settings.filevine_gateway_url
        url = f"{gateway_url}/fv-app/v2/core/projects"
        headers = {
            "Authorization": f"Bearer {credentials['access_token']}",
            "x-fv-orgid": str(credentials.get("org_id", "")),
            "x-fv-userid": str(credentials.get("user_id", "")),
        }
        return url, headers

    # ------------------------------------------------------------------ #
    # Mock helper                                                          #
    # ------------------------------------------------------------------ #

    async def _mock_refresh(
        self, client: httpx.AsyncClient, credentials: dict
    ) -> str:
        resp = await client.post(
            f"{settings.filevine_base_url}/mock/filevine/auth/token",
            json={
                "client_id": credentials.get("client_id", ""),
                "client_secret": credentials.get("client_secret", ""),
            },
        )
        resp.raise_for_status()
        tokens = resp.json()
        new_token = tokens["access_token"]
        credentials["access_token"] = new_token
        if "refresh_token" in tokens:
            credentials["refresh_token"] = tokens["refresh_token"]
        return new_token

    # ------------------------------------------------------------------ #
    # Shared helpers                                                       #
    # ------------------------------------------------------------------ #

    async def _request_with_retry(
        self,
        client: httpx.AsyncClient,
        url: str,
        params: dict,
        headers: dict,
    ) -> httpx.Response:
        response = None
        for attempt in range(MAX_RETRIES):
            response = await client.get(url, params=params, headers=headers)
            if response.status_code == 429 or response.status_code >= 500:
                wait = BACKOFF_BASE * (2**attempt)
                logger.warning(
                    "Filevine %d on attempt %d — retrying in %ds",
                    response.status_code,
                    attempt + 1,
                    wait,
                )
                await asyncio.sleep(wait)
                continue
            return response
        return response

    @staticmethod
    def _extract_field_metadata(records: list[dict]) -> list[dict]:
        """Walk sample records and extract field keys + sample values for LLM mapping."""
        fields: dict[str, dict] = {}

        def _walk(obj: dict | list, prefix: str = "") -> None:
            if isinstance(obj, dict):
                for key, val in obj.items():
                    path = f"{prefix}.{key}" if prefix else key
                    if isinstance(val, (dict, list)):
                        _walk(val, path)
                    else:
                        if path not in fields:
                            fields[path] = {
                                "field_key": path,
                                "label": path.replace(".", " > ").replace("_", " ").title(),
                                "type": type(val).__name__ if val is not None else "string",
                                "samples": [],
                            }
                        if val is not None and len(fields[path]["samples"]) < 5:
                            sample = str(val)
                            if sample not in fields[path]["samples"]:
                                fields[path]["samples"].append(sample)

        for record in records:
            _walk(record)

        return list(fields.values())
