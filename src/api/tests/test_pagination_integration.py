"""Integration: list endpoints page through real rows as cigarlog_app.

The router unit tests mock the session, so they never run the cursor SQL.
Skipped when Postgres is unreachable or the test DB isn't migrated (run
./manage.sh test:db first).
"""
import uuid

import pytest


@pytest.mark.integration
async def test_paging_returns_every_row_once(db_client, mock_user):
    mock_user.role = "admin"
    # Vitola names aren't unique, so equal names exercise the id tie-break.
    tag = uuid.uuid4().hex
    created = []
    for name in (f"{tag}-a", f"{tag}-b", f"{tag}-b", f"{tag}-b", f"{tag}-c"):
        response = await db_client.post("/v1/vitolas", json={"name": name})
        assert response.status_code == 201, response.text
        created.append(response.json()["id"])

    try:
        seen, cursor = [], None
        while True:
            params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
            response = await db_client.get("/v1/vitolas", params=params)
            assert response.status_code == 200, response.text
            body = response.json()
            assert len(body["items"]) <= 2
            seen += [v["id"] for v in body["items"] if v["name"].startswith(tag)]
            cursor = body["next_cursor"]
            if cursor is None:
                break
        assert sorted(seen) == sorted(created)
    finally:
        for vitola_id in created:
            await db_client.delete(f"/v1/vitolas/{vitola_id}")


@pytest.mark.integration
@pytest.mark.parametrize("cursor", ["zzz", "e30=", "WyJhIl0=", "WyJhIiwiYiJd"])
async def test_invalid_cursor_is_a_client_error(db_client, cursor):
    response = await db_client.get("/v1/vitolas", params={"cursor": cursor})
    assert response.status_code == 400
