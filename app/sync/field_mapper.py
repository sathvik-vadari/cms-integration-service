"""
FieldMapper — applies per-firm JSON config to raw CMS payloads.

Supports three mapping patterns:

1. DIRECT: Extract a single field from the raw payload.
   Config: { "source": ["client.name"] }
   Behaviour: Traverses dot-notation path, returns the value.

2. CONCAT: Combine multiple fields with a separator.
   Config: { "source": ["client.first_name", "client.last_name"], "join": " " }
   Behaviour: Resolves each source path, joins non-null values with separator.

3. REMAP: Map CMS-specific values to canonical values.
   Config: { "source": ["status"], "map": {"Open": "active", "Closed": "closed"}, "default": "unknown" }
   Behaviour: Extracts value, looks it up in the map dict. Falls back to default.

Dot notation handles nested dicts and array indices:
  "responsible_attorney.name"  -> raw["responsible_attorney"]["name"]
  "team_members.0.name"       -> raw["team_members"][0]["name"]

Missing/null fields NEVER raise. They resolve to None. A broken field_map
should degrade gracefully, not crash a sync run.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class FieldMapper:
    def __init__(self, field_map: dict):
        self.field_map = field_map

    def map(self, raw: dict) -> dict:
        """
        Apply the field_map config to a raw CMS payload.
        Returns a dict with canonical field names as keys.

        The special key "extra_fields" is treated as a nested dict of
        additional mappings that get flattened into result["extra_fields"].
        """
        result = {}
        for canonical_field, config in self.field_map.items():
            if canonical_field == "extra_fields" and isinstance(config, dict):
                extras = {}
                for extra_key, extra_config in config.items():
                    try:
                        extras[extra_key] = self._resolve(raw, extra_config)
                    except Exception:
                        logger.warning(
                            "FieldMapper: failed to resolve extra_fields.%s", extra_key
                        )
                        extras[extra_key] = None
                result["extra_fields"] = extras
                continue

            try:
                result[canonical_field] = self._resolve(raw, config)
            except Exception:
                logger.warning(
                    "FieldMapper: failed to resolve %s, setting to None", canonical_field
                )
                result[canonical_field] = None
        return result

    def _resolve(self, raw: dict, config: dict) -> Any:
        sources = config.get("source", [])
        join_sep = config.get("join")
        value_map = config.get("map")
        default = config.get("default")

        if not sources:
            return default

        values = [self._extract(raw, path) for path in sources]

        if join_sep is not None:
            non_null = [str(v) for v in values if v is not None]
            return join_sep.join(non_null) if non_null else default

        value = values[0]

        if value_map is not None:
            return value_map.get(str(value), default) if value is not None else default

        return value if value is not None else default

    @staticmethod
    def _extract(data: Any, dotted_path: str) -> Any:
        """
        Traverse a dotted path like "client.first_name" or "team.0.name"
        through nested dicts/lists. Returns None on any missing key or index.
        """
        parts = dotted_path.split(".")
        current = data
        for part in parts:
            if current is None:
                return None
            if isinstance(current, dict):
                current = current.get(part)
            elif isinstance(current, (list, tuple)):
                try:
                    current = current[int(part)]
                except (ValueError, IndexError):
                    return None
            else:
                return None
        return current
