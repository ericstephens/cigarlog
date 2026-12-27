"""Signing key cache: rotation, IdP outages and refetch throttling.

Only the HTTP client and the clock are faked, so verify_token, the cache and
python-jose all run for real.
"""
import asyncio
import time
from unittest.mock import MagicMock

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from jose import jwk, jwt

from app.auth import jwt as auth
from app.config import settings


class SigningKey:
    def __init__(self, kid: str) -> None:
        self.kid = kid
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.pem = private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ).decode()
        self.public = {**jwk.construct(self.pem, "RS256").public_key().to_dict(), "kid": kid}

    def token(self, kid: str | None = None) -> str:
        claims = {"sub": "s1", "aud": settings.JWT_AUDIENCE, "iss": settings.OIDC_ISSUER, "exp": time.time() + 600}
        return jwt.encode(claims, self.pem, algorithm="RS256", headers={"kid": kid or self.kid})


@pytest.fixture(scope="module")
def old_key():
    return SigningKey("old")


@pytest.fixture(scope="module")
def new_key():
    return SigningKey("new")


@pytest.fixture
def idp(monkeypatch, old_key):
    """A fake IdP. Set `keys`, `down`; read `fetches`. Move time with `advance`."""

    class IdP:
        keys = [old_key.public]
        down = False
        fetches = 0
        now = 10_000.0

        def advance(self, seconds):
            self.now += seconds

        async def get(self, url, **kwargs):
            await asyncio.sleep(0)
            if self.down:
                self.now += 15  # a slow timeout, longer than the retry interval
                raise httpx.ConnectError("down")
            if url.endswith("openid-configuration"):
                body = {"jwks_uri": "https://idp/jwks"}
            else:
                self.fetches += 1
                body = {"keys": self.keys}
            return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    fake = IdP()
    monkeypatch.setattr(auth, "_get_async_client", lambda: fake)
    monkeypatch.setattr(auth, "_jwks_cache", {})
    monkeypatch.setattr(auth, "_discovery_cache", {})
    monkeypatch.setattr(auth, "_jwks_lock", asyncio.Lock())
    monkeypatch.setattr(auth, "time", MagicMock(monotonic=lambda: fake.now))
    return fake


async def _status(token: str) -> int:
    try:
        await auth.verify_token(token)
    except HTTPException as exc:
        return exc.status_code
    return 200


async def test_token_signed_with_a_rotated_key_is_accepted(idp, old_key, new_key):
    assert await _status(old_key.token()) == 200
    idp.advance(30)  # well inside the 5-minute cache
    idp.keys = [new_key.public]
    assert await _status(new_key.token()) == 200
    assert idp.fetches == 2


async def test_known_keys_are_cached(idp, old_key):
    for _ in range(5):
        assert await _status(old_key.token()) == 200
        idp.advance(30)
    assert idp.fetches == 1


async def test_forged_key_ids_cannot_flood_the_idp(idp, old_key, new_key):
    assert await _status(old_key.token()) == 200
    idp.advance(30)
    statuses = []
    for i in range(20):
        statuses.append(await _status(new_key.token(kid=f"forged-{i}")))
        idp.advance(0.1)
    assert statuses == [401] + [503] * 19
    assert idp.fetches == 2


async def test_concurrent_requests_share_one_fetch(idp, old_key):
    assert await asyncio.gather(*(_status(old_key.token()) for _ in range(20))) == [200] * 20
    assert idp.fetches == 1


async def test_concurrent_requests_after_a_rotation_all_succeed(idp, old_key, new_key):
    assert await _status(old_key.token()) == 200
    idp.advance(30)
    idp.keys = [new_key.public]
    assert await asyncio.gather(*(_status(new_key.token()) for _ in range(20))) == [200] * 20
    assert idp.fetches == 2


async def test_old_keys_still_work_while_the_idp_is_down(idp, old_key):
    assert await _status(old_key.token()) == 200
    idp.down = True
    idp.advance(auth._JWKS_TTL + 1)
    assert await _status(old_key.token()) == 200
    idp.advance(auth._JWKS_MAX_STALE)
    assert await _status(old_key.token()) == 503


async def test_idp_down_with_no_keys_is_503_then_recovers(idp, old_key):
    idp.down = True
    assert await _status(old_key.token()) == 503
    idp.down = False
    idp.advance(auth._JWKS_RETRY_INTERVAL)
    assert await _status(old_key.token()) == 200


async def test_wrong_signature_for_a_known_key_id_is_401_without_a_refetch(idp, old_key, new_key):
    assert await _status(old_key.token()) == 200
    idp.advance(30)
    assert await _status(new_key.token(kid="old")) == 401
    assert await _status("not-a-token") == 401
    assert idp.fetches == 1


async def test_rotated_key_during_the_throttle_is_retryable(idp, old_key, new_key):
    """503, not 401: the token is valid, we just can't tell yet."""
    assert await _status(old_key.token()) == 200
    idp.advance(1)
    idp.keys = [new_key.public]
    with pytest.raises(HTTPException) as exc:
        await auth.verify_token(new_key.token())
    assert exc.value.status_code == 503
    idp.advance(int(exc.value.headers["Retry-After"]))
    assert await _status(new_key.token()) == 200


async def test_rotated_key_while_the_idp_is_down_is_retryable(idp, old_key, new_key):
    assert await _status(old_key.token()) == 200
    idp.advance(30)
    idp.down = True
    assert await _status(new_key.token()) == 503


async def test_withdrawn_keys_are_not_served_stale(idp, old_key):
    assert await _status(old_key.token()) == 200
    idp.keys = []
    idp.advance(auth._JWKS_TTL)
    assert await _status(old_key.token()) == 503


async def test_userinfo_connection_error_is_503(idp, monkeypatch):
    monkeypatch.setattr(auth, "_discovery_cache", {"doc": {"userinfo_endpoint": "https://idp/u"}, "fetched_at": idp.now})
    monkeypatch.setattr(auth, "_userinfo_cache", type(auth._userinfo_cache)())
    idp.down = True
    with pytest.raises(HTTPException) as exc:
        await auth.fetch_userinfo("tok", "s1")
    assert exc.value.status_code == 503
