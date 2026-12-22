"""JWT verification and OIDC integration.

All HTTP calls use httpx.AsyncClient to avoid blocking the event loop.
"""
import time
from collections import OrderedDict
from typing import Any

import httpx
from fastapi import HTTPException
from jose import ExpiredSignatureError, JWTError, jwt
from jose.exceptions import JWTClaimsError

from app.config import settings

# ---------------------------------------------------------------------------
# Caches with TTL and bounded size
# ---------------------------------------------------------------------------
_JWKS_TTL = 300  # 5 minutes
_DISCOVERY_TTL = 300  # 5 minutes
_USERINFO_TTL = 300  # 5 minutes
_MAX_USERINFO_ENTRIES = 1000  # bounded LRU

_jwks_cache: dict[str, Any] = {}  # {"keys": [...], "fetched_at": float}
_discovery_cache: dict[str, Any] = {}  # {"doc": {...}, "fetched_at": float}
_userinfo_cache: OrderedDict[str, tuple[dict[str, Any], float]] = OrderedDict()

# Shared async client (lazy-initialized)
_async_client: httpx.AsyncClient | None = None


def _get_async_client() -> httpx.AsyncClient:
    """Get or create the shared async HTTP client."""
    global _async_client
    if _async_client is None:
        _async_client = httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=5),
        )
    return _async_client


async def close_async_client() -> None:
    """Close the shared async client (call on app shutdown)."""
    global _async_client
    if _async_client is not None:
        await _async_client.aclose()
        _async_client = None


# ---------------------------------------------------------------------------
# Discovery & JWKS fetching (async)
# ---------------------------------------------------------------------------
async def _discovery() -> dict[str, Any]:
    """Fetch (and cache) the issuer's OIDC discovery document."""
    now = time.monotonic()
    if _discovery_cache.get("doc") and (now - _discovery_cache["fetched_at"]) < _DISCOVERY_TTL:
        return _discovery_cache["doc"]

    discovery_url = f"{settings.OIDC_ISSUER}/.well-known/openid-configuration"
    client = _get_async_client()
    try:
        resp = await client.get(discovery_url)
        resp.raise_for_status()
        doc = resp.json()
    except httpx.HTTPStatusError as exc:
        # If IdP returns an error, don't cache; raise 503 so caller can retry
        if exc.response.status_code >= 500:
            raise HTTPException(status_code=503, detail="OIDC provider unavailable") from exc
        raise HTTPException(status_code=401, detail="Unable to fetch OIDC discovery") from exc
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch OIDC discovery") from exc

    _discovery_cache["doc"] = doc
    _discovery_cache["fetched_at"] = now
    return doc


async def _discover_jwks_uri() -> str:
    """Return the jwks_uri from the OIDC discovery document."""
    try:
        return (await _discovery())["jwks_uri"]
    except KeyError as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch JWKS") from exc


async def _get_jwks(force_refresh: bool = False) -> dict[str, Any]:
    """Fetch JWKS, optionally forcing a refresh (used on unknown kid)."""
    now = time.monotonic()
    if not force_refresh and _jwks_cache.get("keys") and (now - _jwks_cache.get("fetched_at", 0)) < _JWKS_TTL:
        return _jwks_cache

    try:
        jwks_uri = await _discover_jwks_uri()
        client = _get_async_client()
        resp = await client.get(jwks_uri)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code >= 500:
            raise HTTPException(status_code=503, detail="JWKS endpoint unavailable") from exc
        raise HTTPException(status_code=401, detail="Unable to fetch JWKS") from exc
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch JWKS") from exc

    _jwks_cache["keys"] = data.get("keys", [])
    _jwks_cache["fetched_at"] = now
    return _jwks_cache


# ---------------------------------------------------------------------------
# Token verification
# ---------------------------------------------------------------------------
async def verify_token(token: str) -> dict[str, Any]:
    """
    Verify a JWT bearer token against the OIDC JWKS endpoint.

    Returns the claims dict on success.
    Raises HTTPException(401) on validation failure.
    Raises HTTPException(503) on IdP unavailability (retryable).
    """
    # First attempt with cached JWKS
    for attempt in range(2):
        force_refresh = (attempt == 1)
        try:
            jwks = await _get_jwks(force_refresh=force_refresh)
            if not jwks["keys"]:
                raise HTTPException(status_code=503, detail="JWKS has no keys")

            # python-jose accepts the full JWKS dict
            claims = jwt.decode(
                token,
                {"keys": jwks["keys"]},
                algorithms=["RS256", "ES256"],
                issuer=settings.OIDC_ISSUER,
                options={"verify_exp": True, "verify_aud": False},
            )

            _check_token_type(claims)  # Reject ID tokens
            _check_audience(claims)
            _require_sub(claims)  # Require sub, no email fallback
            return claims

        except ExpiredSignatureError as exc:
            raise HTTPException(status_code=401, detail="Token has expired") from exc
        except JWTClaimsError as exc:
            raise HTTPException(status_code=401, detail="Invalid token claims") from exc
        except JWTError as exc:
            # Check if it's a "key not found" error (unknown kid)
            if force_refresh or "key" not in str(exc).lower():
                raise HTTPException(status_code=401, detail="Invalid token") from exc
            # Unknown kid: will retry with force_refresh=True
            continue
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=401, detail="Token verification failed") from exc

    # If we get here, both attempts failed
    raise HTTPException(status_code=401, detail="Invalid token")


def _check_token_type(claims: dict[str, Any]) -> None:
    """Reject ID tokens (typ == "ID" or "JWT" with id token claims).
    
    Per OIDC: ID tokens have `typ` header = "ID" or contain `nonce`/`auth_time`.
    Access tokens have `typ` = "Bearer" or `token_use` = "access" (Cognito).
    """
    # Cognito-style: token_use claim
    token_use = claims.get("token_use")
    if token_use is not None:
        if token_use != "access":
            raise HTTPException(status_code=401, detail="ID tokens not accepted for API access")
        return

    # Keycloak/standard OIDC: check typ header via unverified claims
    # Note: jose doesn't expose header easily; check for ID token claims
    if "nonce" in claims or "auth_time" in claims:
        # These are ID token claims (OIDC Core §2)
        raise HTTPException(status_code=401, detail="ID tokens not accepted for API access")


def _require_sub(claims: dict[str, Any]) -> None:
    """Require 'sub' claim. Do NOT fall back to email (email is mutable)."""
    sub = claims.get("sub")
    if not sub or not isinstance(sub, str):
        raise HTTPException(status_code=401, detail="Token missing 'sub' claim")


def _check_audience(claims: dict[str, Any]) -> None:
    """Require the token to be issued for this API's client (JWT_AUDIENCE).

    - Cognito tokens (have token_use): accept only access tokens whose
      client_id is ours. ID tokens are for the client app, not API calls.
    - Other issuers (Keycloak, mock OIDC): aud must be present and contain ours.
    """
    expected = settings.JWT_AUDIENCE

    # Cognito already handled in _check_token_type
    token_use = claims.get("token_use")
    if token_use is not None:
        if claims.get("client_id") != expected:
            raise HTTPException(status_code=401, detail="Invalid token audience")
        return

    # Standard OIDC: check aud claim
    aud = claims.get("aud")
    if not aud:
        raise HTTPException(status_code=401, detail="Token missing 'aud' claim")
    audiences = [aud] if isinstance(aud, str) else list(aud)
    if expected not in audiences:
        raise HTTPException(status_code=401, detail="Invalid token audience")


# ---------------------------------------------------------------------------
# Userinfo fetching (async, bounded LRU cache)
# ---------------------------------------------------------------------------
async def fetch_userinfo(token: str, sub: str) -> dict[str, Any]:
    """Return the issuer's userinfo for a (already verified) access token.

    Used when the access token carries no email (Cognito). Cached per sub with LRU eviction.
    Raises HTTPException(401) if the endpoint is missing or the call fails.
    Raises HTTPException(503) on IdP unavailability (retryable).
    """
    now = time.monotonic()
    cached = _userinfo_cache.get(sub)
    if cached and (now - cached[1]) < _USERINFO_TTL:
        # Move to end (most recently used)
        _userinfo_cache.move_to_end(sub)
        return cached[0]

    try:
        doc = await _discovery()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="OIDC provider unavailable") from exc

    endpoint = doc.get("userinfo_endpoint")
    if not endpoint:
        raise HTTPException(status_code=401, detail="Token missing email claim (no userinfo endpoint)")

    client = _get_async_client()
    try:
        resp = await client.get(endpoint, headers={"Authorization": f"Bearer {token}"})
        resp.raise_for_status()
        info = resp.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code >= 500:
            raise HTTPException(status_code=503, detail="Userinfo endpoint unavailable") from exc
        raise HTTPException(status_code=401, detail="Unable to fetch user info") from exc
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Unable to fetch user info") from exc

    if info.get("sub") != sub:
        raise HTTPException(status_code=401, detail="User info does not match token")

    # Bounded LRU: evict oldest if at capacity
    if len(_userinfo_cache) >= _MAX_USERINFO_ENTRIES:
        _userinfo_cache.popitem(last=False)  # FIFO eviction
    _userinfo_cache[sub] = (info, now)
    return info