"""Tests for firm CRUD endpoints."""

import pytest
from httpx import AsyncClient

from app.models.db import Firm


@pytest.mark.asyncio
async def test_create_and_list_firm(client: AsyncClient):
    response = await client.post(
        "/api/v1/firms/",
        json={
            "name": "Test Firm",
            "cms_provider": "clio",
            "field_map": {"client_name": {"source": ["client.name"]}},
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Test Firm"
    assert data["cms_provider"] == "clio"

    list_response = await client.get("/api/v1/firms/")
    assert list_response.status_code == 200
    firms = list_response.json()
    assert any(f["name"] == "Test Firm" for f in firms)


@pytest.mark.asyncio
async def test_get_firm_by_id(client: AsyncClient, sample_firm: Firm):
    response = await client.get(f"/api/v1/firms/{sample_firm.id}")
    assert response.status_code == 200
    assert response.json()["name"] == "Test Law Firm"


@pytest.mark.asyncio
async def test_get_nonexistent_firm_returns_404(client: AsyncClient):
    response = await client.get("/api/v1/firms/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_field_map(client: AsyncClient, sample_firm: Firm):
    new_map = {
        "client_name": {"source": ["client.first_name", "client.last_name"], "join": " "}
    }
    response = await client.put(
        f"/api/v1/firms/{sample_firm.id}/field-map",
        json=new_map,
    )
    assert response.status_code == 200
    assert response.json()["field_map"] == new_map
