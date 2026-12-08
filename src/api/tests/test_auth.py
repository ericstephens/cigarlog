"""Tests for auth/jwt.py verify_token function."""
import time
from unittest.mock import MagicMock, patch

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


def test_verify_token_valid(rsa_keypair, jwks):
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
        patch("app.auth.jwt._get_jwks", return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()}),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = "http://localhost:8080/local"
        mock_settings.JWT_AUDIENCE = "cigarlog"

        from app.auth.jwt import verify_token

        result = verify_token(token)

    assert result["sub"] == "test-idp-001"
    assert result["email"] == "test@example.com"


def test_verify_token_expired(rsa_keypair, jwks):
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
        patch("app.auth.jwt._get_jwks", return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()}),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = "http://localhost:8080/local"
        mock_settings.JWT_AUDIENCE = "cigarlog"

        from app.auth.jwt import verify_token

        with pytest.raises(HTTPException) as exc_info:
            verify_token(token)

    assert exc_info.value.status_code == 401


def test_verify_token_wrong_audience(rsa_keypair, jwks):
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
        patch("app.auth.jwt._get_jwks", return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()}),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = "http://localhost:8080/local"
        mock_settings.JWT_AUDIENCE = "cigarlog"

        from app.auth.jwt import verify_token

        with pytest.raises(HTTPException) as exc_info:
            verify_token(token)

    assert exc_info.value.status_code == 401


# ---------------------------------------------------------------------------
# Audience / client binding (Keycloak-style aud, Cognito-style client_id)
# ---------------------------------------------------------------------------

ISS = "http://localhost:8080/local"


def _verify(rsa_keypair, jwks, extra: dict, audience: str = "cigarlog"):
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
        patch("app.auth.jwt._get_jwks", return_value={"keys": jwks["keys"], "fetched_at": time.monotonic()}),
        patch("app.auth.jwt.settings") as mock_settings,
    ):
        mock_settings.OIDC_ISSUER = ISS
        mock_settings.JWT_AUDIENCE = audience
        from app.auth.jwt import verify_token

        return verify_token(token)


def _rejected(rsa_keypair, jwks, extra: dict) -> bool:
    try:
        _verify(rsa_keypair, jwks, extra)
    except HTTPException as exc:
        assert exc.status_code == 401
        return True
    return False


def test_token_without_aud_is_rejected(rsa_keypair, jwks):
    """python-jose skips the audience check when the token has no aud claim;
    verify_token must not."""
    assert _rejected(rsa_keypair, jwks, {"email": "x@example.com"})


def test_aud_list_containing_audience_is_accepted(rsa_keypair, jwks):
    claims = _verify(rsa_keypair, jwks, {"aud": ["account", "cigarlog"]})
    assert claims["sub"] == "test-idp-001"


def test_cognito_access_token_for_our_client_is_accepted(rsa_keypair, jwks):
    claims = _verify(rsa_keypair, jwks, {"token_use": "access", "client_id": "cigarlog"})
    assert claims["client_id"] == "cigarlog"


def test_cognito_access_token_for_other_client_is_rejected(rsa_keypair, jwks):
    assert _rejected(rsa_keypair, jwks, {"token_use": "access", "client_id": "other-client"})


def test_cognito_access_token_without_client_id_is_rejected(rsa_keypair, jwks):
    assert _rejected(rsa_keypair, jwks, {"token_use": "access"})


def test_cognito_id_token_is_rejected(rsa_keypair, jwks):
    """ID tokens are for the client, not for calling the API."""
    assert _rejected(rsa_keypair, jwks, {"token_use": "id", "aud": "cigarlog"})



# ---------------------------------------------------------------------------
# fetch_userinfo
# ---------------------------------------------------------------------------

def _userinfo_env(response_json: dict):
    """Patch discovery + httpx.get for fetch_userinfo; returns (patches, get_mock)."""
    from unittest.mock import MagicMock

    resp = MagicMock()
    resp.json.return_value = response_json
    resp.raise_for_status.return_value = None
    get = MagicMock(return_value=resp)
    return (
        patch("app.auth.jwt._discovery", return_value={"userinfo_endpoint": "https://idp/userinfo"}),
        patch("app.auth.jwt.httpx.get", get),
        patch.dict("app.auth.jwt._userinfo_cache", clear=True),
    ), get


def test_fetch_userinfo_calls_endpoint_with_bearer_and_caches():
    from app.auth.jwt import fetch_userinfo

    patches, get = _userinfo_env({"sub": "s1", "email": "a@b.c", "email_verified": "true"})
    with patches[0], patches[1], patches[2]:
        first = fetch_userinfo("tok", "s1")
        second = fetch_userinfo("tok", "s1")

    assert first == second and first["email"] == "a@b.c"
    get.assert_called_once()
    assert get.call_args.kwargs["headers"] == {"Authorization": "Bearer tok"}


def test_fetch_userinfo_rejects_sub_mismatch():
    from app.auth.jwt import fetch_userinfo

    patches, _ = _userinfo_env({"sub": "someone-else", "email": "v@b.c"})
    with patches[0], patches[1], patches[2]:
        with pytest.raises(HTTPException) as exc:
            fetch_userinfo("tok", "s1")
    assert exc.value.status_code == 401


def test_fetch_userinfo_without_endpoint_is_401():
    from app.auth.jwt import fetch_userinfo

    with (
        patch("app.auth.jwt._discovery", return_value={}),
        patch.dict("app.auth.jwt._userinfo_cache", clear=True),
    ):
        with pytest.raises(HTTPException) as exc:
            fetch_userinfo("tok", "s1")
    assert exc.value.status_code == 401
