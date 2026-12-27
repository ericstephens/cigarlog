# CigarLog API

FastAPI backend for the CigarLog application.

## Quick start

```bash
cd src/api
pip install -e .
uvicorn app.main:app --reload
```

The API will be available at `http://localhost:8000`.

## Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `APP_ENV` | `prod` | `dev` allows the local dev defaults; anything else refuses them at startup |
| `DATABASE_URL` | dev: `cigarlog_app` on `127.0.0.1:5433` | Async URL. Must use the least-privilege `cigarlog_app` role, never `postgres` (bypasses RLS) |
| `OIDC_ISSUER` | `http://localhost:8080/local` | OIDC provider issuer URL (used to fetch JWKS and verify `iss` claim) |
| `JWT_AUDIENCE` | `cigarlog` | Expected `aud` claim in JWTs |
| `RATE_LIMIT_READS_PER_MINUTE` | `600` | Per-user limit on GET requests. Over it, the API returns 429 with `Retry-After` |
| `RATE_LIMIT_WRITES_PER_MINUTE` | `60` | Per-user limit on POST, PATCH and DELETE requests |
| `RATE_LIMIT_IP_REQUESTS_PER_MINUTE` | `1500` | Limit per client IP on all requests except `/healthz`, signed in or not |
| `TRUSTED_PROXIES` | `0` | Number of proxies in front of the API that append to `X-Forwarded-For`. `1` on AWS (the ALB) |
| `MAX_BODY_BYTES` | `262144` | Largest request body. Over it, the API returns 413 |
| `MAX_IMPORT_BODY_BYTES` | `10485760` | Largest request body for the import endpoints |
| `DEBUG` | `false` | Enable SQLAlchemy echo and FastAPI debug mode |

Locally, `./manage.sh api` sets these from the repo-root `.env` (copy `.env.example`).

## Running tests

```bash
cd src/api
pip install -e ".[dev]"
pytest tests/
```

Skip integration tests (which need a live DB):

```bash
pytest tests/ -m "not integration"
```

## Auth flow

1. The browser authenticates with the OIDC provider (authorization code + PKCE) and receives a JWT access token.
2. Every API request includes the token as `Authorization: Bearer <token>`.
3. The API fetches the provider's JWKS from `{OIDC_ISSUER}/.well-known/jwks.json` (cached for 5 minutes) and verifies the token's signature, issuer, audience, and expiry.
4. On first sight of an `idp_subject` (`sub` claim), the API upserts a row in `app_user` — no separate registration step is required.
5. The resolved `app_user.id` and `app_user.role` are set as Postgres session-local variables (`app.current_user_id`, `app.current_role`) so row-level security policies apply to every statement in the transaction.

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/healthz` | Liveness probe — always 200 |
| `GET` | `/readyz` | Readiness probe — checks DB connection |
| `GET` | `/v1/me` | Return current user profile |
| `PATCH` | `/v1/me` | Update `display_name`, `unit_system`, `timezone` |

## Container

Build with Podman:

```bash
podman build -t cigarlog-api src/api/
podman run -p 8000:8000 \
  -e DATABASE_URL=postgresql+asyncpg://... \
  -e OIDC_ISSUER=https://your-idp.example.com \
  -e JWT_AUDIENCE=cigarlog \
  cigarlog-api
```
