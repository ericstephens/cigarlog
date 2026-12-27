"""Tests for get_current_user dependency — specifically the idp_subject merge
path triggered when a user logs in via a new OIDC provider but their email
already exists in the database under a different idp_subject."""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from helpers import make_request


def _make_user(sub="test-sub", email="test@example.com"):
    user = MagicMock()
    user.id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    user.idp_subject = sub
    user.email = email
    user.display_name = "Test"
    user.role = "member"
    user.unit_system = "imperial"
    user.timezone = "UTC"
    user.trusted = False
    user.created_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    user.updated_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return user


@pytest.mark.asyncio
async def test_get_current_user_happy_path():
    """Normal login: existing user with no changes — SELECT only, no commit."""
    from app.deps import get_current_user
    from fastapi.security import HTTPAuthorizationCredentials

    mock_user = _make_user()
    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = mock_user
    # First call (SELECT by sub) returns user, so no upsert/commit needed
    mock_session.execute.return_value = mock_result

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={
            "sub": "test-sub", "email": "test@example.com", "name": "Test"
        })),
        patch("app.deps.set_transaction_identity", new=AsyncMock()),
    ):
        user = await get_current_user(make_request(), creds, mock_session)

    assert user is mock_user
    # SELECT only — no commit because user exists and hasn't changed
    assert mock_session.execute.await_count == 1
    mock_session.commit.assert_not_awaited()
    mock_session.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_upserts_new_user():
    """New user: SELECT returns None, then upsert is called and committed."""
    from app.deps import get_current_user
    from fastapi.security import HTTPAuthorizationCredentials

    mock_user = _make_user()
    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    # First call (SELECT by sub) returns None, second call (upsert) returns user
    mock_result_none = MagicMock()
    mock_result_none.scalars.return_value.first.return_value = None
    mock_result_user = MagicMock()
    mock_result_user.scalars.return_value.first.return_value = mock_user
    mock_session.execute.side_effect = [mock_result_none, mock_result_user]

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={
            "sub": "new-sub", "email": "new@example.com", "name": "New"
        })),
        patch("app.deps.set_transaction_identity", new=AsyncMock()),
    ):
        user = await get_current_user(make_request(), creds, mock_session)

    assert user is mock_user
    assert mock_session.execute.await_count == 2
    mock_session.commit.assert_awaited_once()
    mock_session.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_updates_changed_email():
    """Existing user with changed email: upsert is called and committed."""
    from app.deps import get_current_user
    from fastapi.security import HTTPAuthorizationCredentials

    mock_user = _make_user(email="old@example.com")
    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    # First call (SELECT by sub) returns user with different email
    mock_result_user = MagicMock()
    mock_result_user.scalars.return_value.first.return_value = mock_user
    # Second call (upsert) returns updated user
    mock_user_updated = _make_user(email="new@example.com")
    mock_result_updated = MagicMock()
    mock_result_updated.scalars.return_value.first.return_value = mock_user_updated
    mock_session.execute.side_effect = [mock_result_user, mock_result_updated]

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={
            "sub": "test-sub", "email": "new@example.com", "name": "Test"
        })),
        patch("app.deps.set_transaction_identity", new=AsyncMock()),
    ):
        user = await get_current_user(make_request(), creds, mock_session)

    assert user is mock_user_updated
    assert mock_session.execute.await_count == 2
    mock_session.commit.assert_awaited_once()
    mock_session.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_email_conflict_rejected():
    """Email already exists under a different idp_subject. The dependency must
    roll back and return 409 — never re-point the existing row to the new
    subject (that would allow account takeover via unverified email)."""
    from app.deps import get_current_user
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    from sqlalchemy.exc import IntegrityError

    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    # First call (SELECT by sub) returns None (new user)
    mock_result_none = MagicMock()
    mock_result_none.scalars.return_value.first.return_value = None
    # Second call (upsert) raises IntegrityError
    mock_session.execute.side_effect = [
        mock_result_none,
        IntegrityError("duplicate key", {}, Exception()),
    ]

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={
            "sub": "attacker-sub",
            "email": "victim@example.com",
            "name": "Attacker",
        })),
        patch("app.deps.set_transaction_identity", new=AsyncMock()),
    ):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(make_request(), creds, mock_session)

    assert exc.value.status_code == 409
    mock_session.rollback.assert_awaited_once()
    assert mock_session.execute.await_count == 2
    mock_session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_missing_email_raises_401():
    from app.deps import get_current_user
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")
    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy

    # No email in the token and none from userinfo -> 401, no DB access.
    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={"sub": "some-sub"})),
        patch("app.deps.fetch_userinfo", new=AsyncMock(return_value={"sub": "some-sub", "email_verified": "true"})),
    ):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(make_request(), creds, mock_session)

    assert exc.value.status_code == 401
    mock_session.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_uses_verified_userinfo_email():
    """Cognito-style access token (no email claim): email comes from userinfo."""
    from app.deps import get_current_user
    from fastapi.security import HTTPAuthorizationCredentials

    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = _make_user(email="c@example.com")
    mock_session.execute.return_value = mock_result
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={"sub": "cog-sub", "token_use": "access"})),
        patch("app.deps.fetch_userinfo", new=AsyncMock(return_value={
            "sub": "cog-sub", "email": "c@example.com", "email_verified": "true",
        })) as mock_info,
        patch("app.deps.set_transaction_identity", new=AsyncMock()),
    ):
        await get_current_user(make_request(), creds, mock_session)

    mock_info.assert_called_once_with("tok", "cog-sub")
    params = mock_session.execute.await_args.args[1]
    assert params["email"] == "c@example.com"


@pytest.mark.asyncio
@pytest.mark.parametrize("verified", ["false", False, None])
async def test_get_current_user_rejects_unverified_userinfo_email(verified):
    from app.deps import get_current_user
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")
    info = {"sub": "cog-sub", "email": "victim@example.com"}
    if verified is not None:
        info["email_verified"] = verified

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={"sub": "cog-sub", "token_use": "access"})),
        patch("app.deps.fetch_userinfo", new=AsyncMock(return_value=info)),
    ):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(make_request(), creds, mock_session)

    assert exc.value.status_code == 401
    mock_session.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_missing_token_raises_401():
    from app.deps import get_current_user
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await get_current_user(make_request(), None, AsyncMock())

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_missing_sub_raises_401():
    from app.deps import get_current_user
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with patch("app.deps.verify_token", new=AsyncMock(return_value={})):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(make_request(), creds, AsyncMock())

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_identity_failure_fails_closed():
    """If the RLS identity can't be set, the request must fail (500),
    not continue without an identity."""
    from app.deps import get_current_user
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = _make_user()
    mock_session.execute.return_value = mock_result

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={
            "sub": "test-sub", "email": "test@example.com", "name": "Test"
        })),
        patch(
            "app.deps.set_transaction_identity",
            new=AsyncMock(side_effect=RuntimeError("boom")),
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(make_request(), creds, mock_session)

    assert exc.value.status_code == 500
    mock_session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_set_transaction_identity_uses_bound_params():
    """Identity values must be bound parameters, never interpolated into SQL."""
    from app.auth.middleware import set_transaction_identity

    mock_session = AsyncMock()
    mock_session.info = {}
    mock_session.in_transaction = MagicMock(return_value=True)
    evil = "x', 'admin', true); DROP TABLE app_user; --"
    await set_transaction_identity(mock_session, evil, "member")

    stmt, params = mock_session.execute.await_args.args
    assert evil not in str(stmt)
    assert params == {"user_id": evil, "role": "member"}


@pytest.mark.asyncio
async def test_set_transaction_identity_stores_identity_for_later_transactions():
    """Outside a transaction, it stores the identity and opens one, letting the
    after_begin listener apply it (and re-apply it after every commit)."""
    from app.auth.middleware import IDENTITY_KEY, set_transaction_identity

    mock_session = AsyncMock()
    mock_session.info = {}
    mock_session.in_transaction = MagicMock(return_value=False)
    await set_transaction_identity(mock_session, "uid-1", "admin")

    assert mock_session.info[IDENTITY_KEY] == ("uid-1", "admin")
    mock_session.connection.assert_awaited_once()
    mock_session.execute.assert_not_awaited()


def test_after_begin_listener_applies_stored_identity():
    from app.auth.middleware import IDENTITY_KEY, apply_identity_on_begin

    session = MagicMock()
    session.info = {IDENTITY_KEY: ("uid-1", "member")}
    connection = MagicMock()
    apply_identity_on_begin(session, None, connection)

    stmt, params = connection.execute.call_args.args
    assert "set_config('app.current_user_id'" in str(stmt)
    assert params == {"user_id": "uid-1", "role": "member"}


def test_after_begin_listener_noop_without_identity():
    from app.auth.middleware import apply_identity_on_begin

    session = MagicMock()
    session.info = {}
    connection = MagicMock()
    apply_identity_on_begin(session, None, connection)

    connection.execute.assert_not_called()


def test_session_factory_uses_rls_session():
    from app.db.session import AsyncSessionLocal, RLSSession

    assert AsyncSessionLocal().sync_session_class is RLSSession


# ---------------------------------------------------------------------------
# Tests for login function behavior (disabled/deleted users)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_current_user_rejects_disabled_user():
    """User with disabled_at set should be rejected at login (403).
    
    The user exists but has different email/display_name, triggering upsert
    which raises DBAPIError for disabled user.
    """
    from app.deps import get_current_user
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    from sqlalchemy.exc import DBAPIError

    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    # First call (SELECT by sub) returns existing user with DIFFERENT email
    # (so the code takes the upsert branch)
    mock_user = _make_user(email="old@example.com")
    mock_result_user = MagicMock()
    mock_result_user.scalars.return_value.first.return_value = mock_user
    # Second call (upsert) raises DBAPIError for disabled user
    orig = MagicMock()
    orig.pgcode = "42501"  # insufficient_privilege
    mock_session.execute.side_effect = [
        mock_result_user,
        DBAPIError("Account disabled", {}, orig, code="42501"),
    ]

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={
            "sub": "test-sub", "email": "test@example.com", "name": "Test"
        })),
        patch("app.deps.set_transaction_identity", new=AsyncMock()),
    ):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(make_request(), creds, mock_session)

    assert exc.value.status_code == 403
    mock_session.rollback.assert_awaited()
    assert mock_session.execute.await_count == 2


@pytest.mark.asyncio
async def test_get_current_user_rejects_deleted_user():
    """User with deleted_at set should be rejected at login (403)."""
    from app.deps import get_current_user
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    from sqlalchemy.exc import DBAPIError

    mock_session = AsyncMock()
    mock_session.expunge = MagicMock()  # expunge is sync in SQLAlchemy
    # First call (SELECT by sub) returns existing user with DIFFERENT email
    mock_user = _make_user(email="old@example.com")
    mock_result_user = MagicMock()
    mock_result_user.scalars.return_value.first.return_value = mock_user
    # Second call (upsert) raises DBAPIError for deleted user
    orig = MagicMock()
    orig.pgcode = "42501"  # insufficient_privilege
    mock_session.execute.side_effect = [
        mock_result_user,
        DBAPIError("Account deleted", {}, orig, code="42501"),
    ]

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")

    with (
        patch("app.deps.verify_token", new=AsyncMock(return_value={
            "sub": "test-sub", "email": "test@example.com", "name": "Test"
        })),
        patch("app.deps.set_transaction_identity", new=AsyncMock()),
    ):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(make_request(), creds, mock_session)

    assert exc.value.status_code == 403
    mock_session.rollback.assert_awaited()
    assert mock_session.execute.await_count == 2
