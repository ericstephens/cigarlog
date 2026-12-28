"""Tests for auth/jwt.py verify_token function."""
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException


def _make_test_rsa_key():
    """Generate a temporary RSA key pair for signing test JWTs."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_key = private_key.public_key()
    public_numbers = public_key.public_numbers()
    return private_key, private_pem, public_key, public_numbers


def _int_to_base64url(n: int) -> str:
    import base64

    length = (n.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(n.to_bytes(length, "big")).rstrip(b"=").decode()


def _make_jwks(public_key) -> dict:
    """Build a minimal JWKS from an RSA public key."""
    pub_numbers = public_key.public_numbers()
    return {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": "test-key-1",
                "n": _int_to_base64url(pub_numbers.n),
                "e": _int_to_base64url(pub_numbers.e),
            }
        ]
    }


def _sign_jwt(private_pem: bytes, claims: dict) -> str:
    from jose import jwt

    return jwt.encode(claims, private_pem, algorithm="RS256", headers={"kid": "test-key-1"})


@pytest.fixture
def rsa_keypair():
    private_key, private_pem, public_key, _ = _make_test_rsa_key()
    return private_key, private_pem, public_key


@pytest.fixture
def jwks(rsa_keypair):
    _, _, public_key = rsa_keypair
    return _make_jwks(public_key)


@pytest.mark.asyncio
async def test_verify_token_valid(rsa_keypair, jwks):
    """verify_token with a valid JWT returns claims dict."""
    _, private_pem, _ = rsa_keypair

    claims_in = {
        "sub": "test-idp-001",
        "email": "test@example.com",
        "iss": "http://localhost:8080/local",
        "aud": "cigarlog",
        "exp": int(time.time()) + 3600,
        "iat": int(time.time()),
    }
    token = _sign_jwt(private_pem, claims_in)

    # Patch _get_jwks and settings
    with (
        patch("app.auth.jwt._get_jwks", new=AsyncMock(return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()})),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = "http://localhost:8080/local"
        mock_settings.JWT_AUDIENCE = "cigarlog"

        from app.auth.jwt import verify_token

        result = await verify_token(token)

    assert result["sub"] == "test-idp-001"
    assert result["email"] == "test@example.com"


@pytest.mark.asyncio
async def test_verify_token_expired(rsa_keypair, jwks):
    """verify_token with an expired JWT raises HTTPException 401."""
    _, private_pem, _ = rsa_keypair

    claims_in = {
        "sub": "test-idp-001",
        "email": "test@example.com",
        "iss": "http://localhost:8080/local",
        "aud": "cigarlog",
        "exp": int(time.time()) - 3600,  # expired
        "iat": int(time.time()) - 7200,
    }
    token = _sign_jwt(private_pem, claims_in)

    with (
        patch("app.auth.jwt._get_jwks", new=AsyncMock(return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()})),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = "http://localhost:8080/local"
        mock_settings.JWT_AUDIENCE = "cigarlog"

        from app.auth.jwt import verify_token

        with pytest.raises(HTTPException) as exc_info:
            await verify_token(token)

    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_verify_token_wrong_audience(rsa_keypair, jwks):
    """verify_token with wrong audience raises HTTPException 401."""
    _, private_pem, _ = rsa_keypair

    claims_in = {
        "sub": "test-idp-001",
        "email": "test@example.com",
        "iss": "http://localhost:8080/local",
        "aud": "wrong-audience",
        "exp": int(time.time()) + 3600,
        "iat": int(time.time()),
    }
    token = _sign_jwt(private_pem, claims_in)

    with (
        patch("app.auth.jwt._get_jwks", new=AsyncMock(return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()})),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = "http://localhost:8080/local"
        mock_settings.JWT_AUDIENCE = "cigarlog"

        from app.auth.jwt import verify_token

        with pytest.raises(HTTPException) as exc_info:
            await verify_token(token)

    assert exc_info.value.status_code == 401


# ---------------------------------------------------------------------------
# Audience / client binding (Keycloak-style aud, Cognito-style client_id)
# ---------------------------------------------------------------------------

ISS = "http://localhost:8080/local"


async def _verify(rsa_keypair, jwks, extra: dict, audience: str = "cigarlog"):
    """Sign {iss, sub, exp, iat} + extra and run verify_token."""
    _, private_pem, _ = rsa_keypair
    claims = {
        "sub": "test-idp-001",
        "iss": ISS,
        "exp": int(time.time()) + 3600,
        "iat": int(time.time()),
        **extra,
    }
    token = _sign_jwt(private_pem, claims)
    with (
        patch("app.auth.jwt._get_jwks", new=AsyncMock(return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()})),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = ISS
        mock_settings.JWT_AUDIENCE = audience
        from app.auth.jwt import verify_token

        return await verify_token(token)


async def _rejected(rsa_keypair, jwks, extra: dict) -> bool:
    try:
        await _verify(rsa_keypair, jwks, extra)
    except HTTPException as exc:
        assert exc.status_code == 401
        return True
    return False


@pytest.mark.asyncio
async def test_token_without_aud_is_rejected(rsa_keypair, jwks):
    """python-jose skips the audience check when the token has no aud claim;
    verify_token must not."""
    assert await _rejected(rsa_keypair, jwks, {"email": "x@example.com"})


@pytest.mark.asyncio
async def test_aud_list_containing_audience_is_accepted(rsa_keypair, jwks):
    claims = await _verify(rsa_keypair, jwks, {"aud": ["account", "cigarlog"]})
    assert claims["sub"] == "test-idp-001"


@pytest.mark.asyncio
async def test_cognito_access_token_for_our_client_is_accepted(rsa_keypair, jwks):
    claims = await _verify(rsa_keypair, jwks, {"token_use": "access", "client_id": "cigarlog"})
    assert claims["client_id"] == "cigarlog"


@pytest.mark.asyncio
async def test_cognito_access_token_for_other_client_is_rejected(rsa_keypair, jwks):
    assert await _rejected(rsa_keypair, jwks, {"token_use": "access", "client_id": "other-client"})


@pytest.mark.asyncio
async def test_cognito_access_token_without_client_id_is_rejected(rsa_keypair, jwks):
    assert await _rejected(rsa_keypair, jwks, {"token_use": "access"})


@pytest.mark.asyncio
async def test_cognito_id_token_is_rejected(rsa_keypair, jwks):
    """ID tokens are for the client, not for calling the API."""
    assert await _rejected(rsa_keypair, jwks, {"token_use": "id", "aud": "cigarlog"})


# ---------------------------------------------------------------------------
# New tests: ID token rejection (typ claim)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_keycloak_id_token_rejected(rsa_keypair, jwks):
    """Keycloak-style ID token (with nonce) should be rejected."""
    assert await _rejected(rsa_keypair, jwks, {"nonce": "abc123", "aud": "cigarlog"})


@pytest.mark.asyncio
async def test_keycloak_id_token_with_auth_time_rejected(rsa_keypair, jwks):
    """Keycloak-style ID token (with auth_time) should be rejected."""
    assert await _rejected(rsa_keypair, jwks, {"auth_time": 1234567890, "aud": "cigarlog"})


@pytest.mark.asyncio
async def test_keycloak_access_token_with_auth_time_is_accepted(rsa_keypair, jwks):
    """Keycloak puts auth_time in access tokens too; typ tells them apart."""
    claims = await _verify(
        rsa_keypair, jwks, {"typ": "Bearer", "auth_time": 1234567890, "aud": "cigarlog"}
    )
    assert claims["sub"] == "test-idp-001"


@pytest.mark.asyncio
@pytest.mark.parametrize("typ", ["ID", "Refresh", ""])
async def test_keycloak_non_access_token_typ_is_rejected(rsa_keypair, jwks, typ):
    assert await _rejected(rsa_keypair, jwks, {"typ": typ, "aud": "cigarlog"})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extra",
    [
        {"typ": "Bearer"},
        {"typ": "Bearer", "aud": "other-client"},
        {"typ": "Bearer", "token_use": "id", "aud": "cigarlog"},
    ],
)
async def test_bearer_typ_does_not_skip_the_other_checks(rsa_keypair, jwks, extra):
    assert await _rejected(rsa_keypair, jwks, extra)


# ---------------------------------------------------------------------------
# New tests: sub required (no email fallback)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_token_without_sub_rejected(rsa_keypair, jwks):
    """Token without sub claim should be rejected (no email fallback)."""
    assert await _rejected(rsa_keypair, jwks, {"email": "test@example.com"})


@pytest.mark.asyncio
async def test_token_with_empty_sub_rejected(rsa_keypair, jwks):
    """Token with empty sub claim should be rejected."""
    assert await _rejected(rsa_keypair, jwks, {"sub": "", "email": "test@example.com"})


# ---------------------------------------------------------------------------
# fetch_userinfo
# ---------------------------------------------------------------------------

def _userinfo_env(response_json: dict):
    """Patch discovery + httpx.get for fetch_userinfo; returns (patches, get_mock)."""
    from unittest.mock import MagicMock

    resp = MagicMock()
    resp.json.return_value = response_json
    resp.raise_for_status.return_value = None
    get = AsyncMock(return_value=resp)
    return (
        patch("app.auth.jwt._discovery", new=AsyncMock(return_value={"userinfo_endpoint": "https://idp/userinfo"})),
        patch("app.auth.jwt._get_async_client", return_value=MagicMock(get=get)),
        patch.dict("app.auth.jwt._userinfo_cache", clear=True),
    ), get


@pytest.mark.asyncio
async def test_fetch_userinfo_calls_endpoint_with_bearer_and_caches():
    from app.auth.jwt import fetch_userinfo

    patches, get = _userinfo_env({"sub": "s1", "email": "a@b.c", "email_verified": "true"})
    with patches[0], patches[1], patches[2]:
        first = await fetch_userinfo("tok", "s1")
        second = await fetch_userinfo("tok", "s1")

    assert first == second and first["email"] == "a@b.c"
    assert get.await_count == 1
    assert get.await_args.kwargs["headers"] == {"Authorization": "Bearer tok"}


@pytest.mark.asyncio
@pytest.mark.parametrize("idp_status,expected", [(401, 401), (403, 401), (408, 503), (429, 503), (500, 503)])
async def test_fetch_userinfo_idp_error_status(idp_status, expected):
    """Only a rejected token is a 401; the UI signs the user out on that."""
    import httpx
    from app.auth.jwt import fetch_userinfo

    patches, get = _userinfo_env({})
    request = httpx.Request("GET", "https://idp/userinfo")
    get.return_value = httpx.Response(idp_status, request=request)
    with patches[0], patches[1], patches[2], pytest.raises(HTTPException) as exc:
        await fetch_userinfo("tok", "s1")
    assert exc.value.status_code == expected


@pytest.mark.asyncio
async def test_fetch_userinfo_rejects_sub_mismatch():
    from app.auth.jwt import fetch_userinfo

    patches, _ = _userinfo_env({"sub": "someone-else", "email": "v@b.c"})
    with patches[0], patches[1], patches[2]:
        with pytest.raises(HTTPException) as exc:
            await fetch_userinfo("tok", "s1")
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_fetch_userinfo_without_endpoint_is_401():
    from app.auth.jwt import fetch_userinfo

    with (
        patch("app.auth.jwt._discovery", new=AsyncMock(return_value={})),
        patch.dict("app.auth.jwt._userinfo_cache", clear=True),
    ):
        with pytest.raises(HTTPException) as exc:
            await fetch_userinfo("tok", "s1")
    assert exc.value.status_code == 401


# ---------------------------------------------------------------------------
# New tests: bounded LRU cache
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fetch_userinfo_lru_eviction():
    from app.auth.jwt import fetch_userinfo, _userinfo_cache, _MAX_USERINFO_ENTRIES

    # Fill cache to capacity
    with patch("app.auth.jwt._discovery", new=AsyncMock(return_value={"userinfo_endpoint": "https://idp/userinfo"})):
        for i in range(_MAX_USERINFO_ENTRIES):
            sub = f"user-{i}"
            resp = MagicMock()
            resp.json.return_value = {"sub": sub, "email": f"{sub}@example.com", "email_verified": "true"}
            resp.raise_for_status.return_value = None
            client = MagicMock()
            client.get = AsyncMock(return_value=resp)
            with patch("app.auth.jwt._get_async_client", return_value=client):
                await fetch_userinfo("tok", sub)

    assert len(_userinfo_cache) == _MAX_USERINFO_ENTRIES

    # Add one more - should evict oldest
    sub_new = "user-new"
    resp = MagicMock()
    resp.json.return_value = {"sub": sub_new, "email": f"{sub_new}@example.com", "email_verified": "true"}
    resp.raise_for_status.return_value = None
    client = MagicMock()
    client.get = AsyncMock(return_value=resp)
    with patch("app.auth.jwt._discovery", new=AsyncMock(return_value={"userinfo_endpoint": "https://idp/userinfo"})):
        with patch("app.auth.jwt._get_async_client", return_value=client):
            await fetch_userinfo("tok", sub_new)

    assert len(_userinfo_cache) == _MAX_USERINFO_ENTRIES
    assert "user-0" not in _userinfo_cache
    assert sub_new in _userinfo_cache