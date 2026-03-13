# CMS Integration Service

Unified Case Management System integration that syncs case data from multiple CMS platforms into a single canonical store, exposes a sub-10ms fuzzy name-lookup API for voice agents, and provides an LLM-assisted self-serve onboarding dashboard so non-technical team members can configure new firms without writing code.

## Key Features

- **Multi-CMS support** — Clio (live OAuth + API) and Filevine (realistic mock) behind a single `BaseProvider` interface. Adding a new CMS = one file.
- **Scheduled & manual sync** — APScheduler runs per-firm jobs on a configurable interval. Manual trigger via API returns 202 immediately.
- **Incremental sync** — Only fetches records updated since the last successful run. Cursor checkpointing enables crash-resume mid-pagination.
- **Fuzzy name lookup** — Two-stage matching: PostgreSQL trigram index (sub-10ms candidate retrieval) + RapidFuzz `token_sort_ratio` reranking (handles word-order swaps and transcription noise).
- **LLM-assisted onboarding** — Azure OpenAI analyzes live CMS schemas and proposes field mappings with confidence scores. High-confidence mappings auto-accept; low-confidence ones are flagged for human review.
- **HITL review dashboard** — Next.js frontend for reviewing, overriding, and applying field mappings. Bulk actions, validation gates, and audit logging built in.
- **Per-firm field mapping** — JSONB config supports direct extraction, multi-field joins (first + last name), nested dot-notation, value remapping, and extra fields. No code changes to onboard a new firm.
- **Failure isolation** — Each firm syncs independently. Malformed records are skipped and logged, never crash the run. Concurrent sync guard prevents duplicate runs.

## Architecture

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  Clio API    │     │  Filevine    │     │  Future CMS  │
│  (live)      │     │  (mock)      │     │              │
└──────┬───────┘     └──────┬───────┘     └──────┬───────┘
       │                    │                    │
       └────────┬───────────┘────────────────────┘
                │
        ┌───────▼────────┐
        │  BaseProvider  │   fetch_cases() / inspect_schema()
        └───────┬────────┘
                │
        ┌───────▼────────┐
        │  Sync Engine   │   Orchestrates fetch → map → upsert → checkpoint
        └───────┬────────┘
                │
        ┌───────▼────────┐
        │  FieldMapper   │   Per-firm JSONB config → canonical CaseRecord
        └───────┬────────┘
                │
        ┌───────▼────────┐
        │  PostgreSQL    │   Canonical store + pg_trgm GIN index
        └───────┬────────┘
                │
    ┌───────────┴───────────┐
    │                       │
┌───▼──────────────┐  ┌─────▼────────────────┐
│  Lookup API      │  │  Onboarding Engine   │
│  Voice agents    │  │  LLM auto-mapper +   │
│  call this       │  │  Next.js HITL review │
└──────────────────┘  └──────────────────────┘
```

See `docs/` for the full design documents.

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+ (for the frontend)
- Docker (for PostgreSQL)

### Setup

```bash
# 1. Start PostgreSQL
docker compose up -d postgres

# 2. Create virtualenv and install dependencies
uv venv && source .venv/bin/activate
uv sync

# 3. Configure environment
cp .env.example .env
# Edit .env — set Clio OAuth credentials and Azure OpenAI key

# 4. Run database migrations
alembic upgrade head

# 5. Start the backend
python -m app.main

# 6. Start the frontend (separate terminal)
cd frontend && npm install && npm run dev
```

The backend starts at `http://localhost:8000` (Swagger docs at `/docs`).
The frontend starts at `http://localhost:3000`.

## Onboarding Flow

The self-serve onboarding system eliminates developer dependency for configuring new firms.

| Step                    | What Happens                                                                                                                                                 |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1. **Connect**          | Select a firm from the dashboard. System fetches the live CMS schema — field names, types, and sample values.                                                |
| 2. **Auto-propose**     | LLM analyzes field names + sample values and proposes a mapping for each CMS field to the canonical model. Each proposal gets a confidence score and reason. |
| 3. **HITL Review**      | Proposals shown in the review dashboard. Green = high confidence (auto-accepted). Yellow = medium (flagged). Red = low (blocked until resolved).             |
| 4. **Validate & Save**  | System validates: required fields covered, no broken joins, no unresolved flags. Broken config cannot be saved.                                              |
| 5. **Apply at Runtime** | Saved mapping loaded by FieldMapper on next sync. No code change, no deployment. Audit log records full diff.                                                |

### Frontend Pages

| Page           | Route                     | Purpose                                                             |
| -------------- | ------------------------- | ------------------------------------------------------------------- |
| Firms list     | `/`                       | Overview of all firms with mapping status and sync progress         |
| Add firm       | `/firms/new`              | Create a new firm and select its CMS provider                       |
| Firm detail    | `/firms/[id]`             | Auth setup, trigger sync, fuzzy case lookup, view current field map |
| Mapping review | `/onboarding/[sessionId]` | Review LLM proposals, accept/override/discard, apply mapping        |

## Testing the Clio Flow

```bash
# 1. Create a firm
curl -X POST http://localhost:8000/api/v1/firms/ \
  -H "Content-Type: application/json" \
  -d '{"name": "My Clio Firm", "cms_provider": "clio"}'

# 2. OAuth — open in browser
http://localhost:8000/api/v1/auth/clio/authorize?firm_id=<FIRM_ID>

# 3. Trigger sync
curl -X POST http://localhost:8000/api/v1/sync/trigger/<FIRM_ID>

# 4. Lookup
curl "http://localhost:8000/api/v1/cases/lookup?name=Jon+Smyth&firm_id=<FIRM_ID>"
```

## Testing the Filevine Flow (Mock)

The Filevine mock server runs inside the same process at `/mock/filevine/*`. No separate service needed.

```bash
# 1. Create a firm with mock credentials
curl -X POST http://localhost:8000/api/v1/firms/ \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My Filevine Firm",
    "cms_provider": "filevine",
    "credentials": {"access_token": "mock-filevine-access-token",
                    "refresh_token": "mock-filevine-refresh-token"}
  }'

# 2. Trigger sync (no OAuth needed — mock accepts any token)
curl -X POST http://localhost:8000/api/v1/sync/trigger/<FIRM_ID>

# 3. Lookup
curl "http://localhost:8000/api/v1/cases/lookup?name=Jon+Carmike&firm_id=<FIRM_ID>"
```

Or use the frontend at `http://localhost:3000` — add a Filevine firm, start onboarding, review the AI-proposed mappings, apply, trigger sync, and search.

## Testing the Filevine Flow (Live API)

The live Filevine integration uses their gateway API with Personal Access Token (PAT) auth.
No OAuth redirect needed — credentials are exchanged in a single POST call.

### Prerequisites

1. In Filevine → Settings → Access Tokens, generate a **Personal Access Token (PAT)**
2. In the **Client Secret** tab, create a client ID and client secret

### Connect a live firm

```bash
# 1. Create the firm
curl -X POST http://localhost:8000/api/v1/firms/ \
  -H "Content-Type: application/json" \
  -d '{"name": "My Live Filevine Firm", "cms_provider": "filevine"}'

# 2. Connect credentials (exchanges PAT → bearer token, resolves org/user IDs)
curl -X POST http://localhost:8000/api/v1/auth/filevine/connect \
  -H "Content-Type: application/json" \
  -d '{
    "firm_id": "<FIRM_ID>",
    "client_id": "<your client_id>",
    "client_secret": "<your client_secret>",
    "pat": "<your Personal Access Token>"
  }'
# Response includes org_id, user_id, org_name for verification

# 3. Trigger sync
curl -X POST http://localhost:8000/api/v1/sync/trigger/<FIRM_ID>

# 4. Lookup
curl "http://localhost:8000/api/v1/cases/lookup?name=Jon+Smith&firm_id=<FIRM_ID>"
```

The bearer token is cached in `firms.credentials` and auto-refreshed before expiry — no manual re-auth needed.

## API Endpoints

### Core

| Endpoint                         | Method | Description                        |
| -------------------------------- | ------ | ---------------------------------- |
| `/health`                        | GET    | Liveness check                     |
| `/ready`                         | GET    | Readiness check (DB + scheduler)   |
| `/api/v1/firms/`                 | GET    | List all firms                     |
| `/api/v1/firms/`                 | POST   | Create a firm                      |
| `/api/v1/firms/{id}`             | GET    | Firm details                       |
| `/api/v1/firms/{id}/field-map`   | PUT    | Update field mapping config        |
| `/api/v1/firms/{id}`             | DELETE | Delete a firm                      |
| `/api/v1/auth/clio/authorize`    | GET    | Start Clio OAuth2 flow             |
| `/api/v1/auth/clio/callback`     | GET    | Clio OAuth2 callback               |
| `/api/v1/auth/filevine/connect`  | POST   | Exchange Filevine PAT for token    |
| `/api/v1/sync/trigger/{firm_id}` | POST   | Manual sync trigger (202 async)    |
| `/api/v1/sync/status/{firm_id}`  | GET    | Recent sync run history            |
| `/api/v1/cases/lookup`           | GET    | Fuzzy name lookup for voice agents |

### Onboarding

| Endpoint                                        | Method | Description                                           |
| ----------------------------------------------- | ------ | ----------------------------------------------------- |
| `/api/v1/onboarding/sessions`                   | POST   | Start session: fetch schema, call LLM, save proposals |
| `/api/v1/onboarding/sessions/{id}`              | GET    | Get session with all proposals                        |
| `/api/v1/onboarding/sessions/by-firm/{firm_id}` | GET    | List sessions for a firm                              |
| `/api/v1/onboarding/proposals/{id}`             | PUT    | Update human decision (accept/override/discard)       |
| `/api/v1/onboarding/sessions/{id}/apply`        | POST   | Validate + save to `firms.field_map` + audit log      |

### Filevine Mock

| Endpoint                            | Method | Description               |
| ----------------------------------- | ------ | ------------------------- |
| `/mock/filevine/auth/token`         | POST   | Mock OAuth token exchange |
| `/mock/filevine/core/projects`      | GET    | Paginated project listing |
| `/mock/filevine/core/projects/{id}` | GET    | Single project by ID      |

## Project Structure

```
app/
├── main.py                     # FastAPI app + lifespan (scheduler start/stop)
├── config.py                   # Pydantic settings from .env
├── database.py                 # Async SQLAlchemy engine + session
├── api/
│   ├── auth.py                 # Clio OAuth2 endpoints
│   ├── case_lookup.py          # Fuzzy name lookup (trigram + RapidFuzz)
│   ├── firms.py                # Firm CRUD + field map management
│   ├── health.py               # Health/readiness checks
│   ├── onboarding.py           # LLM-assisted onboarding sessions + proposals
│   └── sync_routes.py          # Manual sync trigger + status
├── models/
│   ├── db.py                   # SQLAlchemy ORM (firms, cases, sync_log, onboarding)
│   └── schemas.py              # Pydantic request/response schemas
├── onboarding/
│   ├── auto_mapper.py          # LLM prompt construction + response parsing
│   └── validator.py            # Proposal validation + field_map builder
├── providers/
│   ├── base.py                 # BaseProvider ABC
│   ├── clio.py                 # Clio API v4 integration (live)
│   ├── filevine.py             # Filevine integration (points at mock)
│   ├── registry.py             # Provider name → class mapping
│   ├── clio_default_field_map.py
│   └── filevine_default_field_map.py
├── sync/
│   ├── engine.py               # Fetch → map → upsert → checkpoint pipeline
│   ├── field_mapper.py         # Per-firm JSONB config → canonical fields
│   └── scheduler.py            # APScheduler management
└── mock/
    └── filevine_mock.py        # Filevine API simulator (8 test projects)

frontend/                       # Next.js 16 + React 19 + Tailwind CSS 4
├── src/
│   ├── app/
│   │   ├── page.tsx            # Firms dashboard — status, progress, quick actions
│   │   ├── layout.tsx          # Root layout with nav
│   │   ├── firms/
│   │   │   ├── new/page.tsx    # Add firm form (provider selection)
│   │   │   └── [firmId]/page.tsx # Firm detail — auth, sync, lookup, field map
│   │   └── onboarding/
│   │       └── [sessionId]/page.tsx # HITL mapping review table
│   ├── components/
│   │   └── nav.tsx             # Top nav bar
│   └── lib/
│       └── api.ts              # Backend API client
└── package.json
```

## Database

PostgreSQL 16 with `pg_trgm` extension for trigram fuzzy search.

| Table                  | Purpose                                                                 |
| ---------------------- | ----------------------------------------------------------------------- |
| `firms`                | One row per law firm. Credentials, field_map, sync schedule.            |
| `cases`                | Canonical case store. Trigram GIN index on `client_name`.               |
| `sync_log`             | Audit trail of every sync run. Cursor state for crash-resume.           |
| `onboarding_sessions`  | LLM analysis sessions — model, tokens, latency, raw response.           |
| `onboarding_proposals` | Per-field mapping proposals with confidence scores and human decisions. |
| `field_mapping_audit`  | Full before/after snapshots whenever `field_map` changes.               |

## Running Tests

```bash
pytest -v
```

## Tech Stack

| Layer     | Technology                                              |
| --------- | ------------------------------------------------------- |
| Backend   | Python 3.11, FastAPI, SQLAlchemy 2 (async), Pydantic v2 |
| Database  | PostgreSQL 16, `pg_trgm`, Alembic migrations            |
| Sync      | APScheduler 3.x, incremental cursor-based pagination    |
| Search    | `pg_trgm` GIN index + RapidFuzz reranking               |
| LLM       | Azure OpenAI (GPT) via `openai` SDK                     |
| Frontend  | Next.js 16, React 19, Tailwind CSS 4                    |
| Dev tools | uv, Ruff, pytest, Docker Compose                        |

## Key Design Decisions

- **Sync-then-lookup** over live passthrough — sub-10ms lookups with zero CMS uptime dependency during voice calls.
- **pg_trgm + RapidFuzz** over Elasticsearch — equivalent quality for <100k rows per firm, no extra service to deploy.
- **APScheduler** over Celery — in-process, no Redis dependency. Production upgrade path: swap to Celery + Redis.
- **LLM auto-propose + HITL review** over fully manual config — shifts effort from "figure it out" to "verify it". Hard gate on unresolved low-confidence prevents silent wrong results.
- **Filevine mock** over ToS violation — demonstrates full architecture without legal risk. Swapping to live API is a one-line credential change.
- **JSONB field_map** over structured mapping table — single-row config update, no migrations per firm.
- **Store full LLM response** — enables debugging and prompt regression testing without re-calling the model.
