from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import fetch_userinfo, verify_token
from app.auth.middleware import set_transaction_identity
from app.db.models import AppUser
from app.db.session import AsyncSessionLocal
from app.rate_limit import enforce_rate_limit

_bearer = HTTPBearer(auto_error=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AppUser:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Missing authorization header")

    claims = await verify_token(credentials.credentials)

    sub: str = claims.get("sub", "")
    email: str = claims.get("email", "")
    name: str = claims.get("name", "") or claims.get("preferred_username", "")
    if not sub:
        raise HTTPException(status_code=401, detail="Token missing sub claim")

    # Before the userinfo call and any query, so throttled requests stay cheap.
    enforce_rate_limit(request, sub)

    if not email:
        # Cognito access tokens carry no email: ask the issuer's userinfo
        # endpoint. Only accept an address the IdP has verified, so a user
        # can't claim (and squat) someone else's unverified email.
        info = await fetch_userinfo(credentials.credentials, sub)
        if str(info.get("email_verified", "")).lower() != "true":
            raise HTTPException(status_code=401, detail="Email not verified")
        email = info.get("email", "")
        name = name or info.get("name", "")
    if not email:
        raise HTTPException(status_code=401, detail="Token missing email claim")

    display_name = name or email.split("@")[0]

    # First, look up the user by sub (no write). Only upsert if new or changed.
    result = await db.execute(
        select(AppUser).where(AppUser.idp_subject == sub)
    )
    user = result.scalars().first()

    if user is None:
        # New user: upsert via SECURITY DEFINER function
        try:
            result = await db.execute(
                select(AppUser).from_statement(
                    text("SELECT * FROM app_login_upsert(:sub, :email, :display_name)")
                ),
                {"sub": sub, "email": email, "display_name": display_name},
            )
            user = result.scalars().first()
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Email is already linked to another account",
            ) from exc
        except DBAPIError as exc:
            await db.rollback()
            if exc.orig and hasattr(exc.orig, 'pgcode') and exc.orig.pgcode == '42501':
                raise HTTPException(status_code=403, detail="Account disabled or deleted") from exc
            raise HTTPException(status_code=500, detail="Database error during login") from exc
    elif user.email != email or user.display_name != display_name:
        # Existing user with changed email/display_name: update via upsert
        try:
            result = await db.execute(
                select(AppUser).from_statement(
                    text("SELECT * FROM app_login_upsert(:sub, :email, :display_name)")
                ),
                {"sub": sub, "email": email, "display_name": display_name},
            )
            user = result.scalars().first()
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Email is already linked to another account",
            ) from exc
        except DBAPIError as exc:
            await db.rollback()
            if exc.orig and hasattr(exc.orig, 'pgcode') and exc.orig.pgcode == '42501':
                raise HTTPException(status_code=403, detail="Account disabled or deleted") from exc
            raise HTTPException(status_code=500, detail="Database error during login") from exc

    if user is None:
        raise HTTPException(status_code=500, detail="Failed to upsert user")

    # Detach the user so a rollback below cannot expire its loaded attributes
    # (an expired object can't lazy-load outside an async greenlet).
    db.expunge(user)

    try:
        await set_transaction_identity(db, str(user.id), str(user.role))
    except Exception as exc:
        # Fail closed: never continue a request without an RLS identity.
        await db.rollback()
        raise HTTPException(
            status_code=500, detail="Failed to establish database identity"
        ) from exc

    return user
