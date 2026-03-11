# CMS Integration Service

Unified Case Management System integration. Syncs case data from multiple CMS platforms into a single canonical store and exposes a fast, fuzzy name-lookup API designed for voice agent consumption.

## Key Features

- **Multi-CMS support** — Clio (live OAuth + API) and Filevine (realistic mock) behind a single `BaseProvider` interface. Adding a new CMS = one file.
- **Scheduled & manual sync** — APScheduler runs per-firm jobs on a configurable interval. Manual trigger via API returns 202 immediately.
- **Incremental sync** — Only fetches records updated since the last successful run. Cursor checkpointing enables crash-resume mid-pagination.
- **Fuzzy name lookup** — Two-stage matching: PostgreSQL trigram index (sub-10ms candidate retrieval) + RapidFuzz `token_sort_ratio` reranking (handles word-order swaps and transcription noise).
- **Per-firm field mapping** — JSONB config supports direct extraction, multi-field joins (first + last name), nested dot-notation, and value remapping. No code changes to onboard a new firm.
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
        │  BaseProvider  │   fetch_cases() / health_check()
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
        ┌───────▼────────┐
        │  Lookup API    │   GET /api/v1/cases/lookup — voice agents call this
        └────────────────┘
```

See `docs/` for the full design document.

## Quick Start

### Prerequisites

- Python 3.11+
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
# Edit .env with your Clio OAuth credentials (client ID, secret)

# 4. Run database migrations
alembic upgrade head

# 5. Start the server
python -m app.main
```

The server starts at `http://127.0.0.1:8000`. Swagger docs at `http://127.0.0.1:8000/docs`.

## Testing the Clio Flow

```bash
# 1. Create a firm
curl -X POST http://127.0.0.1:8000/api/v1/firms/ \
  -H "Content-Type: application/json" \
  -d '{"name": "My Clio Firm", "cms_provider": "clio", "field_map": {...}}'

# 2. OAuth — open in browser
http://127.0.0.1:8000/api/v1/auth/clio/authorize?firm_id=<FIRM_ID>

# 3. Trigger sync
curl -X POST http://127.0.0.1:8000/api/v1/sync/trigger/<FIRM_ID>

# 4. Lookup
curl "http://127.0.0.1:8000/api/v1/cases/lookup?name=Jon+Smyth&firm_id=<FIRM_ID>"
```

## Testing the Filevine Flow

The Filevine mock server runs inside the same process at `/mock/filevine/*`. No separate service needed.

```bash
# 1. Create a firm with mock credentials
curl -X POST http://127.0.0.1:8000/api/v1/firms/ \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My Filevine Firm",
    "cms_provider": "filevine",
    "credentials": {"access_token": "mock-filevine-access-token",
                    "refresh_token": "mock-filevine-refresh-token"},
    "field_map": {
      "client_name": {"source": ["clientFirstName","clientLastName"], "join": " "},
      "case_number": {"source": ["caseNumber"]},
      "status": {"source": ["projectPhase"], "map": {"Active":"active","Settled":"settled","Closed":"closed"}},
      "practice_area": {"source": ["practiceArea"]},
      "assigned_attorney": {"source": ["assignedAttorney.fullName"]},
      "date_opened": {"source": ["dateCreated"]},
      "external_id": {"source": ["projectId.projectId"]}
    }
  }'

# 2. Trigger sync (no OAuth needed — mock accepts any token)
curl -X POST http://127.0.0.1:8000/api/v1/sync/trigger/<FIRM_ID>

# 3. Lookup
curl "http://127.0.0.1:8000/api/v1/cases/lookup?name=Jon+Carmike&firm_id=<FIRM_ID>"
```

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
| `/api/v1/sync/trigger/{firm_id}` | POST   | Manual sync trigger (202 async)    |
| `/api/v1/sync/status/{firm_id}`  | GET    | Recent sync run history            |
| `/api/v1/cases/lookup`           | GET    | Fuzzy name lookup for voice agents |

### Filevine Mock

| Endpoint                            | Method | Description               |
| ----------------------------------- | ------ | ------------------------- |
| `/mock/filevine/auth/token`         | POST   | Mock OAuth token exchange |
| `/mock/filevine/core/projects`      | GET    | Paginated project listing |
| `/mock/filevine/core/projects/{id}` | GET    | Single project by ID      |

## Project Structure

```
app/
├── main.py                  # FastAPI app + lifespan (scheduler start/stop)
├── config.py                # Pydantic settings from .env
├── database.py              # Async SQLAlchemy engine + session
├── api/
│   ├── auth.py              # Clio OAuth2 endpoints
│   ├── case_lookup.py       # Fuzzy name lookup (trigram + RapidFuzz)
│   ├── firms.py             # Firm CRUD + field map management
│   ├── health.py            # Health/readiness checks
│   └── sync_routes.py       # Manual sync trigger + status
├── models/
│   ├── db.py                # SQLAlchemy ORM (firms, cases, sync_log)
│   └── schemas.py           # Pydantic request/response schemas
├── providers/
│   ├── base.py              # BaseProvider ABC
│   ├── clio.py              # Clio API v4 integration (live)
│   ├── filevine.py          # Filevine integration (points at mock)
│   ├── registry.py          # Provider name → class mapping
│   ├── clio_default_field_map.py
│   └── filevine_default_field_map.py
├── sync/
│   ├── engine.py            # Fetch → map → upsert → checkpoint pipeline
│   ├── field_mapper.py      # Per-firm JSONB config → canonical fields
│   └── scheduler.py         # APScheduler management
└── mock/
    └── filevine_mock.py     # Filevine API simulator (8 test projects)
```

## Database

PostgreSQL 16 with `pg_trgm` extension for trigram fuzzy search.

| Table      | Purpose                                                       |
| ---------- | ------------------------------------------------------------- |
| `firms`    | One row per law firm. Credentials, field_map, sync schedule.  |
| `cases`    | Canonical case store. Trigram GIN index on `client_name`.     |
| `sync_log` | Audit trail of every sync run. Cursor state for crash-resume. |

## Running Tests

```bash
pytest -v
```

## Key Design Decisions

- **Sync-then-lookup** over live passthrough — sub-10ms lookups with zero CMS uptime dependency during voice calls.
- **pg_trgm + RapidFuzz** over Elasticsearch — equivalent quality for <100k rows per firm, no extra service to deploy.
- **APScheduler** over Celery — in-process, no Redis dependency. Production upgrade path: swap to Celery + Redis.
- **Filevine mock** over ToS violation — demonstrates full architecture without legal risk. Swapping to live API is a one-line credential change.
- **JSONB field_map** over structured mapping table — single-row config update, no migrations per firm.
