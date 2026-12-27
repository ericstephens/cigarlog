# Critical Security Issues Summary — cigarlog

Generated from repository analysis on 2026-12-22. Issues ranked by **exploitability × blast radius**.

---

## Table

| # | Category | Issue | Severity | Status | Evidence |
|---|----------|-------|----------|--------|----------|
| 1 | **Auth / IdP** | **Keycloak dev realm: `sslRequired: "none"`** — TLS not enforced locally; tokens and passwords sent in cleartext | **Critical** | Open | `keycloak/cigarlog-realm.json:13` |
| 2 | **Auth / IdP** | **Keycloak dev realm: `verifyEmail: false`** — email verification disabled; enables account takeover via email squatting | **Critical** | Open | `keycloak/cigarlog-realm.json:7` |
| 3 | **Auth / IdP** | **Keycloak dev user: default password `changeme-dev`** — known credential in source control | **Critical** | Open | `keycloak/cigarlog-realm.json:74` |
| 4 | **API / Transport** | **Per-user rate limiting** — NFR-X7 specifies 600R/60W per minute per user; enforced after token verification, 429 with `Retry-After`. All requests, signed in or not, are also limited per client IP | **High** | Verified OK | `src/api/app/rate_limit.py`, `src/api/tests/test_rate_limit.py` |
| 5 | **API / Transport** | **No Content-Security-Policy header** — NFR-X6 requires strict CSP; not present in FastAPI middleware | **High** | Open | `src/api/app/main.py:26-32` |
| 6 | **API / Transport** | **CORS allows all methods/headers (`*`)** — over-permissive; should restrict to required verbs and headers | **Medium** | Open | `src/api/app/main.py:30-31` |
| 7 | **API / Transport** | **No HSTS enforcement in API** — NFR-X2 requires TLS 1.2+ and HSTS; no `Strict-Transport-Security` header | **Medium** | Open | `src/api/app/main.py`, `docs/spec.md:313` |
| 8 | **API / Input** | **Request body size limit** — 256 KB, 10 MB for imports; counted as bytes arrive, so chunked requests are covered | **Medium** | Verified OK | `src/api/app/body_limit.py`, `src/api/tests/test_body_limit.py` |
| 9 | **Auth / Token** | **No refresh-token rotation / reuse detection in API layer** — Keycloak has `refreshTokenMaxReuse: 0` but API doesn't validate rotation | **Medium** | Open | `src/api/app/auth/jwt.py`, `keycloak/cigarlog-realm.json:15` |
| 10 | **Auth / Token** | **JWKS cache TTL = 5 min** — key rotation window up to 5 min where revoked keys still accepted, or up to 1 hour if the IdP is unreachable | **Low** | Open | `src/api/app/auth/jwt.py:13` |
| 11 | **DB / RLS** | **`app_user_insert` policy uses `WITH CHECK (true)`** — allows any authenticated user to insert rows for any `idp_subject` (mitigated by `app_login_upsert` being sole write path) | **Low** | Mitigated | `src/db/migrations/versions/0001_initial_schema.py:118-121` |
| 12 | **DB / RLS** | **Catalog tables: `created_by` not covered by `test_rls_coverage.py` USERISH_COLUMNS** — catalog tables have `created_by` FK to `app_user` but test exempts them via logic (they reference app_user transitively, so covered; verify) | **Low** | Verified OK | `src/db/tests/test_rls_coverage.py:34`, `docs/spec-appendix-a.md:74` |
| 13 | **Audit / Logging** | **Audit logging not implemented** — `audit_log` table defined in spec (Appendix A) but no code writes to it | **High** | Missing | `docs/spec-appendix-a.md:281-285`, `grep: no matches` |
| 14 | **Secrets** | **Local `.env` uses `CHANGE_ME` default for `CIGARLOG_APP_DB_PASSWORD`** — migration 0008 uses this if env var unset | **Critical** (prod) / **Low** (dev) | Config-guarded | `src/db/migrations/versions/0008_app_role_and_login_fn.py:34`, `src/api/app/config.py:29-36` |
| 15 | **Secrets** | **Cognito `generate_secret = false` for SPA** — correct for PKCE, but no client secret means no confidential client; relies entirely on PKCE | **Low** (by design) | Accepted | `src/infra/cognito.tf:81` |
| 16 | **Infra / IAM** | **ECS task execution role secrets access** — verify least-privilege: task role should only read its specific secret ARNs | **Medium** | Verify in `src/infra/iam.tf` | `src/infra/secrets.tf:24-27` |
| 17 | **Auth / Session** | **No token binding / device fingerprinting** — bearer tokens usable from any origin if stolen | **Medium** | Open | `src/api/app/auth/jwt.py` |
| 18 | **API / Errors** | **Error details may leak stack traces in `DEBUG=True`** — `settings.DEBUG` passed to FastAPI; ensure `APP_ENV=prod` forces `DEBUG=False` | **Low** | Config-guarded | `src/api/app/main.py:22`, `src/api/app/config.py:15` |

---

## Top 3 Immediate Actions

| Priority | Action | Rationale |
|----------|--------|-----------|
| **P0** | **Fix Keycloak dev realm**: set `sslRequired: "external"`, `verifyEmail: true`, rotate `changeme-dev` password | Prevents credential theft and account takeover in any environment using the realm export |
| **P1** | **Add CSP + HSTS middleware** to FastAPI | NFR-X2/X6 compliance; mitigates XSS and MITM |

---

## Architecture Strengths (Not Issues)

| Area | Control |
|------|---------|
| **DB isolation** | `cigarlog_app` role: `NOSUPERUSER NOBYPASSRLS`; all per-user tables `ENABLE + FORCE RLS` with identity-GUC policies; automated coverage test |
| **Identity propagation** | `after_begin` listener re-applies `SET LOCAL app.current_user_id/role` per transaction — safe behind poolers |
| **Login upsert** | Single `SECURITY DEFINER` function (`app_login_upsert`) owned by `NOLOGIN` role with scoped policy — only reviewed RLS bypass |
| **Email verification** | API rejects unverified emails from Cognito `userinfo`; prevents squatting |
| **Config guardrails** | `APP_ENV=prod` refuses `CHANGE_ME`, `postgres` user, empty passwords |
| **Secrets at runtime** | AWS Secrets Manager → ECS task `secrets` (not `environment`); local `.env` gitignored |
| **Token validation** | Signature + issuer + audience + expiry checked; Cognito `token_use=access` + `client_id` binding; ID tokens rejected |

---

## Notes

- **Severity scale**: Critical = remotely exploitable, full compromise; High = significant data exposure or DoS; Medium = defense-in-depth gap; Low = hygiene / config.
- **Status**: Open = no mitigation in code; Mitigated = compensating control exists; Verified OK = tested and compliant; Missing = spec'd but not built; Config-guarded = blocked by `APP_ENV=prod` check.
- Run `./manage.sh test` before every commit — it exercises RLS coverage, auth, and API tests.
- For auth/RLS/infra/secrets changes: run the `security-reviewer` agent per `CLAUDE.md` workflow.