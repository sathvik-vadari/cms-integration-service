"""
Test fixtures for the CMS Integration Service.

Uses a dedicated test database (hellocounsel_test) so tests never touch dev data.
NullPool avoids "different loop" errors with asyncpg.
"""

import uuid
from datetime import datetime, timezone

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.models.db import Base, Case, Firm

TEST_DATABASE_URL = settings.database_url.rsplit("/", 1)[0] + "/hellocounsel_test"


def _make_test_engine():
    return create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _create_test_tables():
    """Create all tables in the test database once per test session."""
    engine = _make_test_engine()
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    yield
    engine = _make_test_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def db():
    """Session for seeding test data. Fresh engine per test."""
    engine = _make_test_engine()
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    # Cleanup
    async with engine.begin() as conn:
        await conn.execute(text(
            "TRUNCATE cases, sync_log, field_mapping_audit, "
            "onboarding_proposals, onboarding_sessions, firms CASCADE"
        ))
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db: AsyncSession):
    """
    HTTP test client. Uses a test app (no lifespan/scheduler).
    Overrides get_db to use a fresh NullPool engine per request.
    """
    from app.api import auth, case_lookup, firms, health, onboarding, sync_routes
    from app.database import get_db
    from fastapi import FastAPI

    test_app = FastAPI()
    test_app.include_router(health.router)
    test_app.include_router(auth.router)
    test_app.include_router(firms.router)
    test_app.include_router(case_lookup.router)
    test_app.include_router(sync_routes.router)
    test_app.include_router(onboarding.router)

    app_engine = _make_test_engine()
    app_session_factory = async_sessionmaker(
        app_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _override_db():
        async with app_session_factory() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await app_engine.dispose()


@pytest_asyncio.fixture
async def sample_firm(db: AsyncSession) -> Firm:
    """Create a test firm with a Clio-style field map."""
    firm = Firm(
        id=uuid.uuid4(),
        name="Test Law Firm",
        cms_provider="clio",
        credentials={"access_token": "test-token", "refresh_token": "test-refresh"},
        field_map={
            "client_name": {"source": ["client.name"]},
            "case_number": {"source": ["display_number"]},
            "status": {
                "source": ["status"],
                "map": {"Open": "open", "Closed": "closed"},
                "default": "open",
            },
            "practice_area": {"source": ["practice_area.name"]},
            "assigned_attorney": {"source": ["responsible_attorney.name"]},
            "phone": {"source": ["client.primary_phone_number"]},
            "email": {"source": ["client.primary_email_address"]},
            "external_id": {"source": ["id"]},
        },
        is_active=True,
    )
    db.add(firm)
    await db.commit()
    await db.refresh(firm)
    return firm


@pytest_asyncio.fixture
async def sample_cases(db: AsyncSession, sample_firm: Firm) -> list[Case]:
    """Seed cases for lookup testing."""
    cases_data = [
        ("Jonathan Carmichael", "PI-2025-001", "open", "Personal Injury", "Sarah Reeves"),
        ("Maria Garcia", "PI-2025-002", "open", "Personal Injury", "John Chen"),
        ("Robert Johnson", "WC-2025-003", "closed", "Workers Comp", "Sarah Reeves"),
        ("John Smith", "PI-2025-004", "open", "Personal Injury", "Emily Park"),
        ("Jane Smith-Doe", "FA-2025-005", "pending", "Family Law", "Michael Torres"),
    ]
    created = []
    for name, number, status, area, attorney in cases_data:
        case = Case(
            firm_id=sample_firm.id,
            external_id=f"clio-{number}",
            client_name=name,
            case_number=number,
            status=status,
            practice_area=area,
            assigned_attorney=attorney,
            raw_payload={"test": True},
            synced_at=datetime.now(timezone.utc),
        )
        db.add(case)
        created.append(case)
    await db.commit()
    for c in created:
        await db.refresh(c)
    return created
