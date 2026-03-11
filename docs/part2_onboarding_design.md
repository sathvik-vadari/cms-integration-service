# Part 2: Self-Serve Firm Onboarding & Field Mapping

## Problem

Every law firm configures their CMS differently. Two Clio firms may store client names in completely different fields. Today, every new firm requires a developer to manually write field mapping config. This does not scale.

**Goal**: Eliminate the developer dependency entirely. A non-technical onboarding team member should configure a firm's field mappings accurately and confidently — without writing code.

## Solution Overview

An LLM-assisted auto-mapping system with a web-based HITL review interface. The system does the heavy lifting — the human verifies, not figures out.

| Step | What Happens |
|---|---|
| 1. Connect | Onboarding member selects a firm. System fetches the live CMS schema — field names, types, and sample values. |
| 2. Auto-propose | LLM (Azure OpenAI GPT-5.3) analyses field names + sample values and proposes a mapping for each CMS field to the canonical model. Each proposal gets a confidence score and reason. |
| 3. HITL Review | Proposals shown in a Next.js review dashboard. Green = high confidence. Yellow = medium, flagged. Red = low, blocked until human resolves. |
| 4. Validate & Save | System validates: required fields covered, no broken joins, no unresolved red flags. Broken config cannot be saved. |
| 5. Apply at Runtime | Saved mapping loaded by FieldMapper on next sync. No code change, no deployment. Audit log updated with full diff. |

## Architecture Diagram

```mermaid
sequenceDiagram
    participant UI as Next.js Dashboard
    participant API as FastAPI Backend
    participant LLM as Azure OpenAI GPT-5.3
    participant CMS as CMS Provider
    participant DB as PostgreSQL

    UI->>API: POST /onboarding/sessions (firm_id)
    API->>CMS: Fetch schema + sample records
    CMS-->>API: Field keys, types, sample values
    API->>LLM: Prompt with schema inspection payload
    LLM-->>API: Proposed mappings + confidence + reasons
    API->>DB: Save session + proposals
    API-->>UI: Session with proposals

    UI->>UI: Human reviews (accept/override/unmapped)
    UI->>API: PUT /onboarding/proposals/{id} (decision)
    API->>DB: Update proposal

    UI->>API: POST /onboarding/sessions/{id}/apply
    API->>API: Validate (required fields, no conflicts)
    API->>DB: Update firms.field_map + audit log
    API-->>UI: Success
```

## Data Flow

```mermaid
flowchart LR
    subgraph inspect [Schema Inspection]
        CMS[CMS API] --> Raw[Raw Records]
        Raw --> Extract[Extract Fields]
        Extract --> Payload["[{field_key, label, type, samples}]"]
    end

    subgraph llm [LLM Auto-Mapping]
        Payload --> Prompt[System + User Prompt]
        Prompt --> AzureOAI[Azure OpenAI GPT-5.3]
        AzureOAI --> Proposals["[{cms_field, canonical, confidence, reason}]"]
    end

    subgraph review [HITL Review]
        Proposals --> Dashboard[Next.js Dashboard]
        Dashboard --> Decisions[Human Decisions]
    end

    subgraph apply [Apply]
        Decisions --> Validate[Validation Engine]
        Validate --> FieldMap[firms.field_map]
        FieldMap --> Audit[field_mapping_audit]
    end
```

## Database Tables

### onboarding_sessions
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| firm_id | UUID FK | References firms |
| status | VARCHAR | in_progress / completed / failed |
| llm_model | VARCHAR | e.g. "gpt-5.3" |
| llm_prompt_hash | VARCHAR | SHA256 of prompt for regression testing |
| llm_tokens_used | INTEGER | Total tokens consumed |
| llm_latency_ms | INTEGER | LLM call duration |
| llm_raw_response | JSONB | Full unprocessed LLM response |
| schema_payload | JSONB | Schema inspection input sent to LLM |
| created_by | VARCHAR | Who initiated the session |
| created_at | TIMESTAMPTZ | |

### onboarding_proposals
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| session_id | UUID FK | References onboarding_sessions |
| cms_field_key | VARCHAR | Original CMS field key |
| cms_field_label | VARCHAR | Human-readable label |
| sample_values | JSONB | 3-5 sample values from real data |
| proposed_canonical | VARCHAR | LLM's proposed canonical field (nullable) |
| combine_with | JSONB | Other CMS fields to join (for name splits) |
| join_separator | VARCHAR | e.g. " " |
| confidence | VARCHAR | high / medium / low / no_match |
| reason | TEXT | LLM's explanation |
| human_decision | VARCHAR | pending / accepted / overridden / unmapped |
| human_override_canonical | VARCHAR | If overridden, the human's choice |
| created_at | TIMESTAMPTZ | |
| updated_at | TIMESTAMPTZ | |

### field_mapping_audit
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| firm_id | UUID FK | References firms |
| session_id | UUID FK | References onboarding_sessions (nullable) |
| change_type | VARCHAR | onboarding / manual / rollback |
| field_map_before | JSONB | Full snapshot before change |
| field_map_after | JSONB | Full snapshot after change |
| diff | JSONB | Computed diff |
| changed_by | VARCHAR | Who made the change |
| note | TEXT | Optional note |
| created_at | TIMESTAMPTZ | |

## LLM Prompt Strategy

### System Prompt
```
You are mapping CMS fields to a canonical data model for a law firm voice agent integration.

Canonical fields and their meaning:
  client_name      — full client name used for voice lookup (required)
  case_number      — the firm's internal case/matter reference
  status           — current case status (Active, Closed, etc.)
  assigned_attorney — primary attorney on the case
  practice_area    — area of law
  opened_date      — date the case was opened

For each CMS field in the input, return a JSON array where each item has:
  cms_field_key    : the exact CMS field key
  proposed_canonical: canonical field name, or null if no match
  combine_with     : list of other CMS field keys to join (for name splits)
  join_separator   : separator string, usually " "
  confidence       : "high" | "medium" | "low" | "no_match"
  reason           : one sentence explanation

Rules:
- Be conservative. Low confidence beats a wrong mapping.
- If a name is split across first/last fields, combine them.
- Flag ambiguity explicitly. Never guess silently.
- Return only valid JSON. No preamble or markdown.
```

### Confidence Scoring
| Level | When Applied | UI Behaviour |
|---|---|---|
| High (green) | Field label clearly matches canonical. Samples confirm. | Auto-accepted, human can override. |
| Medium (yellow) | Plausible but ambiguous, or sparse samples. | Flagged. Human must confirm or reassign. |
| Low (red) | Cannot determine mapping confidently. | Blocked. Human must resolve. |
| No match | No plausible canonical counterpart. | Listed as unmapped. Not an error. |

## Validation Rules (Hard Gates)

1. `client_name` must be mapped — primary lookup field, required
2. All `combine_with` references must exist in the fetched schema
3. No two CMS fields mapped to same canonical without explicit combine config
4. Zero unresolved low-confidence proposals remaining
5. Validation runs server-side before write — broken config cannot be saved

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/api/v1/onboarding/sessions` | POST | Start session: fetch schema, call LLM, save proposals |
| `/api/v1/onboarding/sessions/{id}` | GET | Get session with all proposals |
| `/api/v1/onboarding/proposals/{id}` | PUT | Update human decision (accept/override/unmapped) |
| `/api/v1/onboarding/sessions/{id}/apply` | POST | Validate + save to firms.field_map + audit log |
| `/api/v1/onboarding/sessions/{id}/reanalyze/{proposal_id}` | POST | Re-run LLM on single field with hint |

## Trade-offs

| Decision | Rationale |
|---|---|
| Dashboard over conversational AI | Reviewing 20-40 fields is faster in a table than a dialogue. |
| LLM auto-propose over fully manual | Shifts effort from "figure it out" to "verify it". |
| Hard gate on red fields | A broken mapping produces silent wrong results for voice agents. Cost of false negative > friction. |
| Store full LLM response | Enables debugging and prompt regression testing without re-calling LLM. |
| Azure OpenAI | Enterprise-grade, existing infrastructure. |
