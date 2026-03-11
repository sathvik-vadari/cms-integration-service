"""
Clio CMS Provider — real integration with Clio API v4.

Clio calls cases "Matters". The /api/v4/matters endpoint returns paginated
records. We use the `fields` parameter to request only the data we need,
and `updated_since` for incremental sync.

Rate limiting: Clio returns 429 when rate-limited. We retry with exponential
backoff (1s -> 2s -> 4s -> 8s -> 16s), then fail if all retries exhausted.

Token refresh: On 401, we attempt one token refresh using the stored
refresh_token. If that fails, the sync is marked as an auth error.
"""

import asyncio
import logging
from datetime import datetime
from typing import AsyncIterator

import httpx

from app.config import settings
from app.providers.base import BaseProvider

logger = logging.getLogger(__name__)

CLIO_MATTERS_FIELDS = ",".join([
    "id",
    "etag",
    "display_number",
    "description",
    "status",
    "open_date",
    "close_date",
    "client{id,name,first_name,last_name,primary_phone_number,primary_email_address}",
    "responsible_attorney{id,name}",
    "practice_area{id,name}",
])

MAX_RETRIES = 5
BACKOFF_BASE = 1  # seconds


class ClioProvider(BaseProvider):
    @property
    def provider_name(self) -> str:
        return "clio"

    async def fetch_cases(
        self,
        credentials: dict,
        since: datetime | None = None,
        cursor: str | None = None,
    ) -> AsyncIterator[tuple[list[dict], str | None]]:
        access_token = credentials["access_token"]
        base_url = f"{settings.clio_base_url}/api/v4/matters.json"

        params: dict = {"fields": CLIO_MATTERS_FIELDS, "limit": 200, "order": "id(asc)"}
        if since:
            params["updated_since"] = since.isoformat()
        if cursor:
            params["page_token"] = cursor

        async with httpx.AsyncClient(timeout=30.0) as client:
            while True:
                headers = {"Authorization": f"Bearer {access_token}"}
                response = await self._request_with_retry(client, base_url, params, headers)

                if response.status_code == 401:
                    logger.info("Clio 401 — attempting token refresh")
                    access_token = await self._refresh_token(credentials)
                    headers = {"Authorization": f"Bearer {access_token}"}
                    response = await self._request_with_retry(client, base_url, params, headers)

                if response.status_code >= 400:
                    logger.error(
                        "Clio API error %d: %s", response.status_code, response.text
                    )
                response.raise_for_status()
                data = response.json()
                matters = data.get("data", [])

                paging = data.get("meta", {}).get("paging", {})
                next_cursor = paging.get("next")

                logger.info(
                    "Clio fetch: %d matters returned, next_cursor=%s",
                    len(matters),
                    "yes" if next_cursor else "no",
                )

                yield matters, next_cursor

                if not next_cursor:
                    break

                params["page_token"] = next_cursor

    async def inspect_schema(self, credentials: dict) -> list[dict]:
        """Fetch a few Clio matters and extract field metadata for LLM mapping."""
        access_token = credentials["access_token"]
        base_url = f"{settings.clio_base_url}/api/v4/matters.json"
        params = {"fields": CLIO_MATTERS_FIELDS, "limit": 5}

        async with httpx.AsyncClient(timeout=30.0) as client:
            headers = {"Authorization": f"Bearer {access_token}"}
            response = await client.get(base_url, params=params, headers=headers)
            if response.status_code == 401:
                access_token = await self._refresh_token(credentials)
                headers = {"Authorization": f"Bearer {access_token}"}
                response = await client.get(base_url, params=params, headers=headers)
            response.raise_for_status()
            matters = response.json().get("data", [])

        return self._extract_field_metadata(matters)

    @staticmethod
    def _extract_field_metadata(records: list[dict]) -> list[dict]:
        """Walk through sample records and build per-field metadata."""
        fields: dict[str, dict] = {}

        def _walk(obj: dict | list, prefix: str = ""):
            if isinstance(obj, dict):
                for key, val in obj.items():
                    path = f"{prefix}.{key}" if prefix else key
                    if isinstance(val, dict):
                        _walk(val, path)
                    elif isinstance(val, list):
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

    async def health_check(self, credentials: dict) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{settings.clio_base_url}/api/v4/users/who_am_i.json",
                    headers={"Authorization": f"Bearer {credentials['access_token']}"},
                    params={"fields": "id,name"},
                )
                return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def _request_with_retry(
        self,
        client: httpx.AsyncClient,
        url: str,
        params: dict,
        headers: dict,
    ) -> httpx.Response:
        """
        GET with exponential backoff on 429 (rate limit) and 5xx (server error).
        Non-retryable errors (4xx except 429) return immediately.
        """
        for attempt in range(MAX_RETRIES):
            response = await client.get(url, params=params, headers=headers)

            if response.status_code == 429 or response.status_code >= 500:
                wait = BACKOFF_BASE * (2 ** attempt)
                logger.warning(
                    "Clio %d on attempt %d — retrying in %ds",
                    response.status_code, attempt + 1, wait,
                )
                await asyncio.sleep(wait)
                continue

            return response

        return response

    async def _refresh_token(self, credentials: dict) -> str:
        """
        Exchange refresh_token for a new access_token.
        Updates the credentials dict in-place so the caller can persist it.
        Raises httpx.HTTPStatusError if refresh fails.
        """
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{settings.clio_base_url}/oauth/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": credentials["refresh_token"],
                    "client_id": settings.clio_client_id,
                    "client_secret": settings.clio_client_secret,
                },
            )
            response.raise_for_status()
            tokens = response.json()
            credentials["access_token"] = tokens["access_token"]
            if "refresh_token" in tokens:
                credentials["refresh_token"] = tokens["refresh_token"]
            return tokens["access_token"]
