import time
from typing import Any

import httpx
from fastapi import HTTPException
from jose import ExpiredSignatureError, JWTError, jwt
from jose.exceptions import JWTClaimsError

from app.config import settings

# Simple module-level caches.
_jwks_cache: dict[str, Any] = {}  # {"keys": [...], "fetched_at": float}
_JWKS_TTL = 300  # 5 minutes
_discovery_cache: dict[str, Any] = {}  # {"doc": {...}, "fetched_at": float}
_userinfo_cache: dict[str, tuple[dict[str, Any], float]] = {}  # sub -> (info, at)
_USERINFO_TTL = 300  # 5 minutes


def _discovery() -> dict[str, Any]:
    """Fetch (and cache) the issuer's OIDC discovery document."""
    now = time.monotonic()
    if _discovery_cache.get("doc") and (now - _discovery_cache["fetched_at"]) < _JWKS_TTL:
        return _discovery_cache["doc"]
    discovery_url = f"{settings.OIDC_ISSUER}/.well-known/openid-configuration"
    try:
        resp = httpx.get(discovery_url, timeout=10)
        resp.raise_for_status()
        doc = resp.json()
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch OIDC discovery") from exc
    _discovery_cache["doc"] = doc
    _discovery_cache["fetched_at"] = now
    return doc


def _discover_jwks_uri() -> str:
    """Return the jwks_uri from the OIDC discovery document."""
    try:
        return _discovery()["jwks_uri"]
    except KeyError as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch JWKS") from exc


def _get_jwks() -> dict[str, Any]:
    now = time.monotonic()
    if _jwks_cache.get("keys") and (now - _jwks_cache.get("fetched_at", 0)) < _JWKS_TTL:
        return _jwks_cache

    try:
        jwks_uri = _discover_jwks_uri()
        resp = httpx.get(jwks_uri, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch JWKS") from exc

    _jwks_cache["keys"] = data.get("keys", [])
    _jwks_cache["fetched_at"] = now
    return _jwks_cache


def verify_token(token: str) -> dict[str, Any]:
    """
    Verify a JWT bearer token against the OIDC JWKS endpoint.

    Returns the claims dict on success.
    Raises HTTPException(401) on any failure.
    """
    try:
        jwks = _get_jwks()
        # jose can accept the full JWKS dict
        # Audience is checked by _check_audience below: python-jose silently
        # skips its own check when the token has no aud claim, and Cognito
        # access tokens carry client_id instead of aud.
        claims = jwt.decode(
            token,
            {"keys": jwks["keys"]},
            algorithms=["RS256", "ES256"],
            issuer=settings.OIDC_ISSUER,
            options={"verify_exp": True, "verify_aud": False},
        )
        _check_audience(claims)
        return claims
    except ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Token has expired") from exc
    except JWTClaimsError as exc:
        raise HTTPException(status_code=401, detail="Invalid token claims") from exc
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Token verification failed") from exc


def _check_audience(claims: dict[str, Any]) -> None:
    """Require the token to be issued for this API's client (JWT_AUDIENCE).

    - Cognito tokens (have token_use): accept only access tokens whose
      client_id is ours. ID tokens are for the client app, not API calls.
    - Other issuers (Keycloak, mock OIDC): aud must be present and contain ours.
    """
    expected = settings.JWT_AUDIENCE
    token_use = claims.get("token_use")
    if token_use is not None:
        if token_use != "access" or claims.get("client_id") != expected:
            raise HTTPException(status_code=401, detail="Invalid token claims")
        return

    aud = claims.get("aud")
    audiences = [aud] if isinstance(aud, str) else list(aud or [])
    if expected not in audiences:
        raise HTTPException(status_code=401, detail="Invalid token claims")


def fetch_userinfo(token: str, sub: str) -> dict[str, Any]:
    """Return the issuer's userinfo for a (already verified) access token.

    Used when the access token carries no email (Cognito). Cached per sub.
    Raises HTTPException(401) if the endpoint is missing or the call fails.
    """
    now = time.monotonic()
    cached = _userinfo_cache.get(sub)
    if cached and (now - cached[1]) < _USERINFO_TTL:
        return cached[0]

    endpoint = _discovery().get("userinfo_endpoint")
    if not endpoint:
        raise HTTPException(status_code=401, detail="Token missing email claim")
    try:
        resp = httpx.get(
            endpoint, headers={"Authorization": f"Bearer {token}"}, timeout=10
        )
        resp.raise_for_status()
        info = resp.json()
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch user info") from exc

    if info.get("sub") != sub:
        raise HTTPException(status_code=401, detail="User info does not match token")
    _userinfo_cache[sub] = (info, now)
    return info
