"""JWT verification and OIDC integration.

All HTTP calls use httpx.AsyncClient to avoid blocking the event loop.
"""
import asyncio
import logging
import time
from collections import OrderedDict
from typing import Any

import httpx
from fastapi import HTTPException
from jose import ExpiredSignatureError, JWTError, jwt
from jose.exceptions import JWTClaimsError

from app.config import settings

_logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Caches with TTL and bounded size
# ---------------------------------------------------------------------------
_JWKS_TTL = 300  # 5 minutes
_JWKS_MAX_STALE = 3600  # keep using old keys this long if the IdP is down
_JWKS_RETRY_INTERVAL = 10  # at most one fetch per 10 s, so forged tokens can't flood the IdP
_DISCOVERY_TTL = 300  # 5 minutes
_USERINFO_TTL = 300  # 5 minutes
_MAX_USERINFO_ENTRIES = 1000  # bounded LRU

_jwks_cache: dict[str, Any] = {}  # {"keys": [...], "fetched_at": float, "attempted_at": float}
_jwks_lock = asyncio.Lock()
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
    except Exception as exc:
        # Not the caller's fault: 503 (retryable), not 401 (which signs the user out).
        raise HTTPException(status_code=503, detail="OIDC provider unavailable") from exc

    _discovery_cache["doc"] = doc
    _discovery_cache["fetched_at"] = now
    return doc


async def _discover_jwks_uri() -> str:
    """Return the jwks_uri from the OIDC discovery document."""
    try:
        return (await _discovery())["jwks_uri"]
    except KeyError as exc:
        raise HTTPException(status_code=503, detail="OIDC provider has no jwks_uri") from exc


async def _get_jwks(unknown_kid: str | None = None) -> dict[str, Any]:
    """Return the issuer's signing keys, from cache when possible.

    Pass `unknown_kid` when a token names a key that is not in the cache: the
    IdP may have rotated its keys, so refetch before the TTL runs out.

    If the IdP is down, keep serving the last keys for up to _JWKS_MAX_STALE.
    Raises HTTPException(503) when there are no usable keys.
    """
    if _jwks_lock.locked() and unknown_kid is None and _jwks_usable():
        # Another request is already refreshing; don't make this one wait for it.
        return _jwks_cache

    if _jwks_needs_fetch(unknown_kid):
        async with _jwks_lock:
            # Another request may have done the fetch while this one waited.
            if _jwks_needs_fetch(unknown_kid):
                await _refresh_jwks()

    if not _jwks_usable():
        raise HTTPException(status_code=503, detail="JWKS endpoint unavailable")
    return _jwks_cache


def _jwks_usable() -> bool:
    return bool(_jwks_cache.get("keys")) and time.monotonic() - _jwks_cache["fetched_at"] < _JWKS_MAX_STALE


def _jwks_needs_fetch(unknown_kid: str | None) -> bool:
    now = time.monotonic()
    if "attempted_at" in _jwks_cache and now - _jwks_cache["attempted_at"] < _JWKS_RETRY_INTERVAL:
        return False
    if not _jwks_usable() or now - _jwks_cache["fetched_at"] >= _JWKS_TTL:
        return True
    return unknown_kid is not None and not _has_kid(_jwks_cache, unknown_kid)


async def _refresh_jwks() -> None:
    """Fetch the keys into the cache. On failure, log and leave the old keys."""
    try:
        resp = await _get_async_client().get(await _discover_jwks_uri())
        resp.raise_for_status()
        # An empty list is an answer, not an outage: the IdP has withdrawn its keys.
        _jwks_cache["keys"] = resp.json()["keys"]
        _jwks_cache["fetched_at"] = time.monotonic()
    except Exception as exc:
        _logger.warning("JWKS refresh failed", exc_info=exc)
    finally:
        # Set after the attempt, so a slow timeout still counts as recent.
        _jwks_cache["attempted_at"] = time.monotonic()


def _has_kid(jwks: dict[str, Any], kid: str) -> bool:
    return any(key.get("kid") == kid for key in jwks["keys"])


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
    try:
        kid = jwt.get_unverified_header(token).get("kid")
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc

    started = time.monotonic()
    jwks = await _get_jwks()
    if isinstance(kid, str) and not _has_kid(jwks, kid):
        jwks = await _get_jwks(unknown_kid=kid)

    try:
        # python-jose accepts the full JWKS dict
        claims = jwt.decode(
            token,
            {"keys": jwks["keys"]},
            algorithms=["RS256", "ES256"],
            issuer=settings.OIDC_ISSUER,
            options={"verify_exp": True, "verify_aud": False},
        )
    except ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Token has expired") from exc
    except JWTClaimsError as exc:
        raise HTTPException(status_code=401, detail="Invalid token claims") from exc
    except JWTError as exc:
        if isinstance(kid, str) and not _has_kid(jwks, kid) and jwks["fetched_at"] < started:
            # The refetch was throttled or failed, so this may be a new, valid key.
            raise HTTPException(
                status_code=503,
                detail="Signing key not available yet",
                headers={"Retry-After": str(_JWKS_RETRY_INTERVAL)},
            ) from exc
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Token verification failed") from exc

    _check_token_type(claims)  # Reject ID tokens
    _check_audience(claims)
    _require_sub(claims)  # Require sub, no email fallback
    return claims


def _check_token_type(claims: dict[str, Any]) -> None:
    """Accept only access tokens. The claims are already signature-checked.

    - Cognito: `token_use` must be "access".
    - Keycloak: `typ` claim must be "Bearer" (ID tokens have "ID"). Its access
      tokens also carry `auth_time`, so that claim does not mean "ID token" here.
    - Issuers with neither claim: reject tokens with ID token claims (`nonce`,
      `auth_time`).
    """
    token_use = claims.get("token_use")
    if token_use is not None:
        if token_use != "access":
            raise HTTPException(status_code=401, detail="ID tokens not accepted for API access")
        return

    typ = claims.get("typ")
    if typ is not None:
        if typ != "Bearer":
            raise HTTPException(status_code=401, detail="Only access tokens are accepted for API access")
        return

    if "nonce" in claims or "auth_time" in claims:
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
        # The UI signs the user out on a 401, so a throttled lookup must not be one.
        if exc.response.status_code >= 500 or exc.response.status_code in (408, 429):
            raise HTTPException(status_code=503, detail="Userinfo endpoint unavailable") from exc
        raise HTTPException(status_code=401, detail="Unable to fetch user info") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Userinfo endpoint unavailable") from exc

    if info.get("sub") != sub:
        raise HTTPException(status_code=401, detail="User info does not match token")

    # Bounded LRU: evict oldest if at capacity
    if len(_userinfo_cache) >= _MAX_USERINFO_ENTRIES:
        _userinfo_cache.popitem(last=False)  # FIFO eviction
    _userinfo_cache[sub] = (info, now)
    return info