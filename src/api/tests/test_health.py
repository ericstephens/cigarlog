"""Tests for /healthz and /readyz endpoints."""
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.exc import OperationalError


@pytest.mark.asyncio
async def test_healthz_returns_200(client: AsyncClient):
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_readyz_returns_200_when_db_up(app: FastAPI, client: AsyncClient):
    """readyz should return 200 when the DB execute succeeds."""
    from app.deps import get_db

    async def _dep():
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=None)
        yield mock_session

    app.dependency_overrides[get_db] = _dep
    try:
        response = await client.get("/readyz")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_readyz_returns_503_when_db_unreachable(app: FastAPI, client: AsyncClient):
    """readyz should return 503 when the DB raises an exception."""
    from app.deps import get_db

    async def _broken_db():
        mock_session = AsyncMock()
        mock_session.execute.side_effect = OperationalError(
            "connection refused", None, None
        )
        yield mock_session

    app.dependency_overrides[get_db] = _broken_db
    try:
        response = await client.get("/readyz")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.json()["status"] == "error"
