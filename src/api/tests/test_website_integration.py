"""Integration: brands and lounges save their website through a real driver.

The router unit tests mock the session, so they accept values that asyncpg
rejects. Skipped when the test DB is unavailable (run ./manage.sh test:db first).
"""
import uuid

import pytest
from sqlalchemy import text

pytestmark = [
    pytest.mark.integration,
    pytest.mark.parametrize("path", ["/v1/brands", "/v1/lounges"]),
]


async def _listed(db_client, path, record_id):
    cursor = None
    while True:
        params = {"limit": 100} | ({"cursor": cursor} if cursor else {})
        response = await db_client.get(path, params=params)
        assert response.status_code == 200, response.text
        body = response.json()
        for item in body["items"]:
            if item["id"] == record_id:
                return item
        cursor = body["next_cursor"]
        assert cursor is not None, f"{record_id} not listed"


async def test_website_is_saved_updated_and_cleared(db_client, mock_user, path):
    mock_user.role = "admin"
    response = await db_client.post(
        path, json={"name": uuid.uuid4().hex, "website": "https://example.com/a?b=c"}
    )
    assert response.status_code == 201, response.text
    record = response.json()
    url = f"{path}/{record['id']}"
    try:
        assert record["website"] == "https://example.com/a?b=c"

        response = await db_client.patch(url, json={"website": "https://example.org/new"})
        assert response.status_code == 200, response.text
        listed = await _listed(db_client, path, record["id"])
        assert listed["website"] == "https://example.org/new"

        # A PATCH that omits the website must leave it alone.
        response = await db_client.patch(url, json={"notes": "n"})
        assert response.json()["website"] == "https://example.org/new"

        response = await db_client.patch(url, json={"website": None})
        assert response.status_code == 200, response.text
        assert response.json()["website"] is None
    finally:
        await db_client.delete(url)


@pytest.mark.parametrize("website", ["example.com", "javascript:alert(1)"])
async def test_non_http_website_is_a_client_error(db_client, mock_user, path, website):
    mock_user.role = "admin"
    response = await db_client.post(
        path, json={"name": uuid.uuid4().hex, "website": website}
    )
    assert response.status_code == 422


async def test_invalid_stored_website_does_not_break_the_list(db_client, db_engine, mock_user, path):
    """Rows saved before the API validated websites can hold any text."""
    mock_user.role = "admin"
    response = await db_client.post(path, json={"name": uuid.uuid4().hex})
    assert response.status_code == 201, response.text
    record_id = response.json()["id"]
    table = {"/v1/brands": "brand", "/v1/lounges": "lounge"}[path]
    try:
        async with db_engine.begin() as conn:
            await conn.execute(
                text(f"UPDATE {table} SET website = 'example.com' WHERE id = :id"),
                {"id": record_id},
            )
        listed = await _listed(db_client, path, record_id)
        assert listed["website"] == "example.com"

        # Editing another field must work too.
        response = await db_client.patch(f"{path}/{record_id}", json={"notes": "n"})
        assert response.status_code == 200, response.text
    finally:
        await db_client.delete(f"{path}/{record_id}")
