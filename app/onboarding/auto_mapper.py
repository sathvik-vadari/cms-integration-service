"""
LLM Auto-Mapper — proposes field mappings using Azure OpenAI.

Given a schema inspection payload (field keys, labels, types, sample values),
the LLM proposes a mapping from each CMS field to the canonical model with
a confidence score and reason. The prompt is grounded on real schema data
to minimize hallucination.
"""

import hashlib
import json
import logging
import time
from dataclasses import dataclass

from openai import AzureOpenAI

from app.config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are mapping CMS fields to a canonical data model for a law firm voice agent integration.

Canonical fields (typed columns):
  client_name       — full client name used for voice lookup (REQUIRED)
  case_number       — the firm's internal case/matter reference
  status            — current case status (Active, Closed, etc.)
  assigned_attorney — primary attorney on the case
  practice_area     — area of law
  opened_date       — date the case was opened
  phone             — client phone number
  email             — client email address

For fields that don't match a canonical column but contain USEFUL information
(e.g. insurance company, accident date, case value, notes, billing info),
propose them as extra fields using the format "extra_fields.<key_name>".
Choose a clean snake_case key name that describes the data.

For fields that are purely internal/system (IDs, etags, pagination cursors,
timestamps used only for sync), mark them as "discard".

For each CMS field in the input, return a JSON array where each item has:
  cms_field_key     : the exact CMS field key from the input
  proposed_canonical: canonical field name, "extra_fields.<key>", or null
  combine_with      : list of other CMS field keys to join (for name splits), or []
  join_separator    : separator string when combining, usually " ", or null
  confidence        : "high" | "medium" | "low" | "no_match"
  disposition       : "canonical" | "extra" | "discard"
  reason            : one sentence explanation

Rules:
- Be conservative. Low confidence beats a wrong mapping.
- If a name is split across first/last fields, combine them for client_name.
  Set combine_with on the FIRST field, mark the SECOND as discard.
- If a field like "clientFullName" already contains the full name, map directly.
- Fields with useful domain data that don't fit canonical → propose as extra_fields.
- Internal system fields (id, etag, created_at, etc.) → discard.
- Flag ambiguity explicitly. Never guess silently.
- Return ONLY a valid JSON array. No preamble, no markdown fences.
"""


@dataclass
class AutoMapResult:
    proposals: list[dict]
    model: str
    tokens_used: int
    latency_ms: int
    prompt_hash: str
    raw_response: dict


def run_auto_mapper(schema_payload: list[dict]) -> AutoMapResult:
    """Call Azure OpenAI to propose field mappings."""
    client = AzureOpenAI(
        azure_endpoint=settings.azure_openai_endpoint,
        api_key=settings.azure_openai_api_key,
        api_version=settings.azure_openai_api_version,
    )

    user_message = f"CMS Schema:\n{json.dumps(schema_payload, indent=2)}"
    prompt_hash = hashlib.sha256(
        (SYSTEM_PROMPT + user_message).encode()
    ).hexdigest()[:16]

    start = time.perf_counter()

    response = client.chat.completions.create(
        model=settings.azure_openai_deployment,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        max_completion_tokens=4096,
    )

    latency_ms = int((time.perf_counter() - start) * 1000)
    raw_text = response.choices[0].message.content or ""
    tokens_used = response.usage.total_tokens if response.usage else 0

    raw_response = {
        "choices": [{"message": {"content": raw_text}}],
        "model": response.model,
        "usage": {
            "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
            "completion_tokens": response.usage.completion_tokens if response.usage else 0,
            "total_tokens": tokens_used,
        },
    }

    proposals = _parse_llm_response(raw_text)

    logger.info(
        "Auto-mapper: %d proposals, %d tokens, %dms",
        len(proposals),
        tokens_used,
        latency_ms,
    )

    return AutoMapResult(
        proposals=proposals,
        model=settings.azure_openai_deployment,
        tokens_used=tokens_used,
        latency_ms=latency_ms,
        prompt_hash=prompt_hash,
        raw_response=raw_response,
    )


def _parse_llm_response(raw_text: str) -> list[dict]:
    """Parse the LLM JSON response, stripping markdown fences if present."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        logger.error("LLM returned invalid JSON: %s", text[:500])
        raise ValueError(f"LLM returned invalid JSON: {text[:200]}")

    if not isinstance(data, list):
        raise ValueError("LLM response is not a JSON array")

    return data
