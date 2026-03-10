"""Tests for the case lookup API — fuzzy search quality."""

import pytest
from httpx import AsyncClient

from app.models.db import Case, Firm


@pytest.mark.asyncio
async def test_exact_match(client: AsyncClient, sample_firm: Firm, sample_cases: list[Case]):
    response = await client.get(
        "/api/v1/cases/lookup",
        params={"name": "Jonathan Carmichael", "firm_id": str(sample_firm.id)},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["results"]) > 0
    assert data["results"][0]["client_name"] == "Jonathan Carmichael"
    assert data["results"][0]["match_score"] > 90


@pytest.mark.asyncio
async def test_misspelled_name(client: AsyncClient, sample_firm: Firm, sample_cases: list[Case]):
    """Voice transcription: 'Jon Carmike' should still find 'Jonathan Carmichael'."""
    response = await client.get(
        "/api/v1/cases/lookup",
        params={"name": "Jon Carmike", "firm_id": str(sample_firm.id)},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["results"]) > 0
    assert data["results"][0]["client_name"] == "Jonathan Carmichael"


@pytest.mark.asyncio
async def test_reversed_word_order(
    client: AsyncClient, sample_firm: Firm, sample_cases: list[Case]
):
    """'Smith John' should match 'John Smith' via token_sort_ratio."""
    response = await client.get(
        "/api/v1/cases/lookup",
        params={"name": "Smith John", "firm_id": str(sample_firm.id)},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["results"]) > 0
    top_names = [r["client_name"] for r in data["results"]]
    assert "John Smith" in top_names


@pytest.mark.asyncio
async def test_no_match_returns_empty(
    client: AsyncClient, sample_firm: Firm, sample_cases: list[Case]
):
    response = await client.get(
        "/api/v1/cases/lookup",
        params={"name": "ZZZZXXXXXNOTANAME", "firm_id": str(sample_firm.id)},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["results"]) == 0


@pytest.mark.asyncio
async def test_response_includes_latency(
    client: AsyncClient, sample_firm: Firm, sample_cases: list[Case]
):
    response = await client.get(
        "/api/v1/cases/lookup",
        params={"name": "John", "firm_id": str(sample_firm.id)},
    )
    assert response.status_code == 200
    data = response.json()
    assert "latency_ms" in data
    assert data["latency_ms"] >= 0


@pytest.mark.asyncio
async def test_missing_firm_id_returns_422(client: AsyncClient):
    response = await client.get("/api/v1/cases/lookup", params={"name": "test"})
    assert response.status_code == 422
