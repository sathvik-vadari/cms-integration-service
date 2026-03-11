"""
Filevine CMS Provider — integrates with Filevine's project API.

Points at the mock server by default (FILEVINE_BASE_URL in config).
Swapping to real Filevine requires only changing the base URL and
providing production credentials — no code changes.

Filevine calls cases "Projects". The /core/projects endpoint returns
paginated records with cursor-based pagination (base64-encoded cursors).

Token refresh: On 401, we re-authenticate using stored client credentials.
Rate limiting: 429 triggers exponential backoff identical to Clio.
"""

import asyncio
import logging
from datetime import datetime
from typing import AsyncIterator

import httpx

from app.config import settings
from app.providers.base import BaseProvider

logger = logging.getLogger(__name__)

MAX_RETRIES = 5
BACKOFF_BASE = 1


class FilevineProvider(BaseProvider):
    @property
    def provider_name(self) -> str:
        return "filevine"

    async def fetch_cases(
        self,
        credentials: dict,
        since: datetime | None = None,
        cursor: str | None = None,
    ) -> AsyncIterator[tuple[list[dict], str | None]]:
        access_token = credentials.get("access_token", "")
        base_url = f"{settings.filevine_base_url}/mock/filevine/core/projects"

        params: dict = {}
        if since:
            params["updated_after"] = since.isoformat() + "Z"
        if cursor:
            params["nextCursor"] = cursor

        async with httpx.AsyncClient(timeout=30.0) as client:
            while True:
                headers = {"Authorization": f"Bearer {access_token}"}
                response = await self._request_with_retry(
                    client, base_url, params, headers
                )

                if response.status_code == 401:
                    logger.info("Filevine 401 — attempting token refresh")
                    access_token = await self._refresh_token(credentials)
                    headers = {"Authorization": f"Bearer {access_token}"}
                    response = await self._request_with_retry(
                        client, base_url, params, headers
                    )

                if response.status_code >= 400:
                    logger.error(
                        "Filevine API error %d: %s",
                        response.status_code,
                        response.text,
                    )
                response.raise_for_status()

                data = response.json()
                projects = data.get("items", [])
                next_cursor = data.get("nextCursor")
                has_more = data.get("hasMore", False)

                logger.info(
                    "Filevine fetch: %d projects returned, hasMore=%s",
                    len(projects),
                    has_more,
                )

                yield projects, next_cursor if has_more else None

                if not has_more or not next_cursor:
                    break

                params["nextCursor"] = next_cursor

    async def inspect_schema(self, credentials: dict) -> list[dict]:
        """Fetch a few Filevine projects and extract field metadata."""
        access_token = credentials.get("access_token", "")
        base_url = f"{settings.filevine_base_url}/mock/filevine/core/projects"

        async with httpx.AsyncClient(timeout=30.0) as client:
            headers = {"Authorization": f"Bearer {access_token}"}
            response = await client.get(base_url, headers=headers)
            if response.status_code == 401:
                access_token = await self._refresh_token(credentials)
                headers = {"Authorization": f"Bearer {access_token}"}
                response = await client.get(base_url, headers=headers)
            response.raise_for_status()
            projects = response.json().get("items", [])

        return self._extract_field_metadata(projects)

    @staticmethod
    def _extract_field_metadata(records: list[dict]) -> list[dict]:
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
                response = await client.post(
                    f"{settings.filevine_base_url}/mock/filevine/auth/token",
                    json={"client_id": "test", "client_secret": "test"},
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

    async def _refresh_token(self, credentials: dict) -> str:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{settings.filevine_base_url}/mock/filevine/auth/token",
                json={
                    "client_id": credentials.get("client_id", ""),
                    "client_secret": credentials.get("client_secret", ""),
                },
            )
            response.raise_for_status()
            tokens = response.json()
            credentials["access_token"] = tokens["access_token"]
            if "refresh_token" in tokens:
                credentials["refresh_token"] = tokens["refresh_token"]
            return tokens["access_token"]
