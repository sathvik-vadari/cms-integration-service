# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Backend

```bash
# Start PostgreSQL (required before anything else)
docker compose up -d postgres

# Install dependencies (uses uv)
uv venv && source .venv/bin/activate
uv sync

# Run database migrations
alembic upgrade head

# Start backend (http://localhost:8000, Swagger at /docs)
python -m app.main

# Run all tests
pytest -v

# Run a single test file
pytest tests/test_sync/test_field_mapper.py -v

# Run a single test
pytest tests/test_api/test_case_lookup.py::test_fuzzy_lookup -v

# Lint
ruff check .
ruff format .
```

### Frontend

```bash
cd frontend
npm install
npm run dev    # http://localhost:3000
npm run build
npm run lint
```

### Database migrations

```bash
# Create a new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head

# Rollback one step
alembic downgrade -1
```

## Architecture

The service syncs case data from multiple CMS platforms (Clio, Filevine) into a single PostgreSQL canonical store, then exposes a fuzzy name-lookup API for voice agents.

### Data flow

```
CMS API → BaseProvider.fetch_cases() → SyncEngine → FieldMapper → PostgreSQL cases table → Lookup API
```

1. **Providers** (`app/providers/`) — Each CMS is an adapter implementing `BaseProvider` (ABC in `base.py`). The interface has three methods: `fetch_cases()` (async generator yielding batches + cursor), `health_check()`, and `inspect_schema()` (for LLM onboarding). Register new providers in `registry.py`.

2. **Sync Engine** (`app/sync/engine.py`) — Orchestrates fetch→map→upsert→checkpoint. It's CMS-agnostic and mapper-agnostic. Key behaviors: concurrent sync guard per firm, incremental sync via `since` timestamp from last successful run, cursor checkpointing after each batch for crash recovery, per-record failure isolation (bad records skipped, never crash the run).

3. **FieldMapper** (`app/sync/field_mapper.py`) — Applies a firm's JSONB `field_map` config to raw CMS dicts. Supports three patterns: `direct` (dot-notation path), `concat` (multi-field join with separator), `remap` (value mapping with default). Dot notation supports nested dicts and array indices. Missing fields always resolve to `None`, never raise.

4. **Canonical model** — `app/models/canonical.py` defines `CaseRecord` (Pydantic). Every CMS maps to this shape. `extra_fields` (JSONB) holds useful domain data that doesn't fit typed columns.

5. **Fuzzy lookup** — Two-stage: PostgreSQL `pg_trgm` GIN index on `client_name` for sub-10ms candidate retrieval, then `RapidFuzz token_sort_ratio` reranking for word-order tolerance. Implemented in `app/api/case_lookup.py`.

6. **LLM onboarding** (`app/onboarding/`) — `auto_mapper.py` calls Azure OpenAI with the CMS schema + sample values to propose `field_map` entries with confidence scores. `validator.py` enforces hard gates (client_name required, no unresolved low/medium confidence, no duplicate canonical mappings without combine). `build_field_map()` converts approved proposals to the JSONB config FieldMapper consumes.

7. **Scheduler** (`app/sync/scheduler.py`) — APScheduler runs in-process (no Redis/Celery needed). Registered in FastAPI lifespan in `main.py`. Per-firm configurable interval.

### Key models (`app/models/db.py`)

- `firms` — One row per law firm. `credentials` (JSONB), `field_map` (JSONB), `cms_provider` (string), `sync_interval_minutes`.
- `cases` — Canonical case store. Unique constraint on `(firm_id, external_id)` enables atomic UPSERT. GIN trigram index on `client_name`.
- `sync_log` — Audit trail + cursor state for crash-resume. `status` = `running | completed | failed`.
- `onboarding_sessions` + `onboarding_proposals` — LLM mapping sessions. Full raw LLM response stored for debugging/regression.
- `field_mapping_audit` — Before/after snapshots whenever `field_map` changes.

### Configuration (`app/config.py`)

All config via `pydantic-settings` from `.env`. Key vars: `DATABASE_URL`, `CLIO_CLIENT_ID/SECRET`, `AZURE_OPENAI_ENDPOINT/API_KEY/DEPLOYMENT`, `DEFAULT_SYNC_INTERVAL_MINUTES`. See `.env.example`.

### Frontend (`frontend/`)

Next.js 16 + React 19 + Tailwind CSS 4. API client in `src/lib/api.ts`. Pages: `/` (firms dashboard), `/firms/new` (add firm), `/firms/[firmId]` (auth, sync, lookup, field map), `/onboarding/[sessionId]` (HITL review table).

### Testing

Tests use a real PostgreSQL test database (`hellocounsel_test`). `conftest.py` creates/drops tables per session and truncates between tests. The test client creates a minimal FastAPI app without the scheduler lifespan. Provider tests use `pytest-httpx` to mock HTTP responses.

### Filevine live vs mock

`FilevineProvider` auto-detects which mode to use from `credentials`:
- **Mock**: credentials contain `access_token` starting with `mock-` → hits `/mock/filevine/core/projects`
- **Live**: credentials contain `client_id` + `pat` → uses the gateway API at `filevine_gateway_url`

Live auth flow (PAT-based, no OAuth redirect):
1. `POST /api/v1/auth/filevine/connect` → exchanges PAT for bearer token via `identity.filevine.com/connect/token`, then resolves `org_id`/`user_id` via `GetUserOrgsWithToken`
2. All credentials (including cached `access_token`, `expires_at`, `org_id`, `user_id`) are stored in `firms.credentials` JSONB and refreshed automatically before expiry
3. Live requests send `Authorization: Bearer`, `x-fv-orgid`, `x-fv-userid` headers to `{gateway_url}/fv-app/v2/core/projects`

Live credentials shape:
```json
{
  "client_id": "...", "client_secret": "...", "pat": "...",
  "gateway_url": "https://api.filevine.io",
  "access_token": "...", "expires_at": "...",
  "org_id": "...", "user_id": "..."
}
```

### Adding a new CMS provider

1. Create `app/providers/<name>.py` implementing `BaseProvider`
2. Add a default field map at `app/providers/<name>_default_field_map.py`
3. Register the provider in `app/providers/registry.py`
4. No other changes needed — the sync engine and onboarding flow work automatically.
