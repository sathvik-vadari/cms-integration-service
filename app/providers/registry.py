"""
Provider registry — maps provider names to their implementations.

Adding a new CMS: import the class, add one line to PROVIDERS.
"""

from app.providers.base import BaseProvider
from app.providers.clio import ClioProvider

PROVIDERS: dict[str, type[BaseProvider]] = {
    "clio": ClioProvider,
}


def get_provider(name: str) -> BaseProvider:
    cls = PROVIDERS.get(name)
    if not cls:
        raise ValueError(f"Unknown CMS provider: {name!r}. Available: {list(PROVIDERS.keys())}")
    return cls()
