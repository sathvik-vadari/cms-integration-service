# CMS Integration Service

Unified Case Management System Integration for HelloCounsel.ai

## Quick Start

```bash
# 1. Start Postgres
docker compose up postgres -d

# 2. Install dependencies
pip install -e ".[dev]"

# 3. Copy env and configure
cp .env.example .env
# Edit .env with your Clio credentials

# 4. Run migrations
alembic upgrade head

# 5. Start the server
uvicorn app.main:app --reload
```

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Liveness check |
| `/ready` | GET | Readiness check (DB connectivity) |
| `/api/v1/firms/` | GET/POST | List/create firms |
| `/api/v1/firms/{id}` | GET | Firm details |
| `/api/v1/firms/{id}/field-map` | PUT | Update field mapping |
| `/api/v1/auth/clio/authorize` | GET | Start Clio OAuth flow |
| `/api/v1/auth/clio/callback` | GET | Clio OAuth callback |
| `/api/v1/sync/trigger/{firm_id}` | POST | Manual sync trigger |
| `/api/v1/sync/status/{firm_id}` | GET | Recent sync history |
| `/api/v1/cases/lookup` | GET | Fuzzy name lookup |

## Architecture

See `docs/design.md` for the full design document.

## Running Tests

```bash
pytest -v
```
