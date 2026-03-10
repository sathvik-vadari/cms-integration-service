"""
Abstract base class for all CMS providers.

Every CMS adapter (Clio, Filevine, etc.) implements this interface.
The sync engine only ever calls fetch_cases() and health_check() --
it never knows which CMS it's talking to.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import AsyncIterator


class BaseProvider(ABC):
    @abstractmethod
    async def fetch_cases(
        self,
        credentials: dict,
        since: datetime | None = None,
        cursor: str | None = None,
    ) -> AsyncIterator[tuple[list[dict], str | None]]:
        """
        Yields (batch_of_raw_cases, next_cursor) tuples.

        - credentials: provider-specific auth dict from firms.credentials
        - since: only return cases updated after this timestamp (incremental sync)
        - cursor: resume pagination from this point (crash recovery)
        - next_cursor=None in the yielded tuple means this is the final page

        Each batch is a list of raw dicts exactly as the CMS API returned them.
        The sync engine handles mapping to canonical form.
        """
        yield  # pragma: no cover

    @abstractmethod
    async def health_check(self, credentials: dict) -> bool:
        """Return True if the provider is reachable and credentials are valid."""
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Short identifier: 'clio', 'filevine', etc."""
        ...
