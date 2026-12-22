"""Role-based access control helpers."""
from fastapi import HTTPException
from app.db.models import AppUser


def require_admin(user: AppUser) -> None:
    """Require admin role."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")


def require_curator_or_admin(user: AppUser) -> None:
    """Require curator or admin role (for catalog writes per spec FR-E5)."""
    if user.role not in ("curator", "admin"):
        raise HTTPException(status_code=403, detail="Curator or admin access required")


def require_admin_or_self(user: AppUser, target_user_id: str) -> None:
    """Require admin or the user themselves (for profile updates)."""
    if user.role != "admin" and str(user.id) != target_user_id:
        raise HTTPException(status_code=403, detail="Admin or self access required")