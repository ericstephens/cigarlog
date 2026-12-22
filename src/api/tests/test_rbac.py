"""Tests for RBAC helpers."""
from app.db.models import AppUser
from app.auth.rbac import require_admin, require_curator_or_admin, require_admin_or_self
from fastapi import HTTPException
import uuid


def _make_user(role: str = "member", user_id: str | None = None) -> AppUser:
    return AppUser(
        id=uuid.UUID(user_id or "00000000-0000-0000-0000-000000000001"),
        idp_subject="test-sub",
        email="test@example.com",
        display_name="Test",
        role=role,
        unit_system="imperial",
        timezone="UTC",
        trusted=False,
        adult_attested_at=None,
        created_at=None,
        updated_at=None,
    )


def test_require_admin_allows_admin():
    """Admin role passes."""
    user = _make_user(role="admin")
    require_admin(user)  # Should not raise


def test_require_admin_rejects_curator():
    """Curator role rejected."""
    user = _make_user(role="curator")
    try:
        require_admin(user)
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        assert False, "Expected HTTPException"


def test_require_admin_rejects_member():
    """Member role rejected."""
    user = _make_user(role="member")
    try:
        require_admin(user)
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        assert False, "Expected HTTPException"


def test_require_curator_or_admin_allows_curator():
    """Curator role passes."""
    user = _make_user(role="curator")
    require_curator_or_admin(user)  # Should not raise


def test_require_curator_or_admin_allows_admin():
    """Admin role passes."""
    user = _make_user(role="admin")
    require_curator_or_admin(user)  # Should not raise


def test_require_curator_or_admin_rejects_member():
    """Member role rejected."""
    user = _make_user(role="member")
    try:
        require_curator_or_admin(user)
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        assert False, "Expected HTTPException"


def test_require_admin_or_self_allows_admin():
    """Admin can access any user."""
    admin = _make_user(role="admin", user_id="00000000-0000-0000-0000-000000000001")
    target_user_id = "00000000-0000-0000-0000-000000000002"
    require_admin_or_self(admin, target_user_id)  # Should not raise


def test_require_admin_or_self_allows_self():
    """User can access themselves."""
    user = _make_user(role="member", user_id="00000000-0000-0000-0000-000000000001")
    require_admin_or_self(user, "00000000-0000-0000-0000-000000000001")  # Should not raise


def test_require_admin_or_self_rejects_other_member():
    """Member cannot access another user."""
    user = _make_user(role="member", user_id="00000000-0000-0000-0000-000000000001")
    try:
        require_admin_or_self(user, "00000000-0000-0000-0000-000000000002")
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        assert False, "Expected HTTPException"