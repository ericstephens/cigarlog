# cigarlog codebase review: UI, API, DB

**Date:** 2026-12-11
**Scope:** `src/ui`, `src/api`, `src/db` at commit `52f02a9`
**Method:** Three independent read-only reviews, one per layer, each run by a separate agent that read the code and ran that layer's checks. I merged them and removed duplicate findings. I re-checked a sample of the top findings against the code myself (marked ✔ below). Everything else was checked by the reviewing agent only.

**Test state at review time:** db 80 passed, api 106 passed, ui 46 passed. `tsc -b` is clean and oxlint gives 7 warnings. All tests pass, yet none of the High findings below are caught by a test.

---

## 1. Bottom line

The security core is sound:
- Login uses code + PKCE redirect.
- JWT verification is strict.
- The login upsert refuses email takeover.
- The RLS identity is set per transaction and fails closed.
- The DB guardrail test is solid.

The problems sit around that core, and fall into four groups:

1. **Two user-facing features are broken, and the tests can't see it.** Every catalog Delete shows an error in the UI. Creating a cigar with blank optional fields fails with a 422.
2. **The roles in the code don't match the spec.**
   - Curators can't write the catalog, although the spec and CLAUDE.md say they can.
   - Disabled or deleted users keep full access.
   - Logout doesn't end the identity-provider session.
3. **The database doesn't back up the API's role checks.** `cigarlog_app` can update its own `role`/`trusted` columns and can insert any `app_user` row. The "defense in depth" claim in CLAUDE.md fails for the most sensitive columns.
4. **There are two sources of truth, and they have drifted.**
   - The two model copies differ from the migrations. `alembic check` fails today, and autogenerate would make email uniqueness case-sensitive.
   - Five entities are each copy-pasted across UI, API client and router, so a fix lands in one copy and not the others.

Most of these come from the same root cause: **tests mock the layer boundary.** MSW echoes back whatever the UI sends, and router tests mock both the user and the database. As a result, contract bugs, constraint violations and role rules are never tested end to end.

---

## 2. Priority actions

| # | Pri | Action | Layers | Effort |
|---|---|---|---|---|
| 1 | High | Fix `fetchWithAuth` so a 204 empty body doesn't break Delete. Map blank optional form fields to `null` in one shared helper. | UI | S |
| 2 | High | Reject users with `disabled_at` / `deleted_at` set at login (in the function or in `deps.py`), and add a test. | API, DB | S |
| 3 | High | Narrow `app_user` privileges in a new migration: revoke INSERT and table-wide UPDATE from `cigarlog_app`, then grant UPDATE only on `display_name, unit_system, timezone, updated_at`. Drop the `WITH CHECK (true)` insert policy. Add a test that self-promotion fails. Extend `test_rls_coverage` to flag `WITH CHECK (true)`. | DB | M |
| 4 | High | Make logout call `signoutRedirect()` instead of `removeUser()`. Handle 401 centrally: on token expiry, redirect to login instead of showing empty lists. | UI | S |
| 5 | High | Decide the curator rule. Then implement it once, as a `require_role(...)` dependency in the API and a `canEditCatalog(role)` check in the UI. | API, UI | S |
| 6 | Med | Fix the model drift: use CITEXT in the model, add `ix_lounge_name`, and run `alembic check` in CI. Replace the API model copy with a shared package, or add a test that compares the two. | DB, API | M |
| 7 | Med | Validate input in the API: field limits in the schemas, `exclude_none` on PATCH, FK existence checks, and `IntegrityError` mapped to 409/422 instead of 500. | API | M |
| 8 | Med | Add catalog constraints: FK indexes on `cigar`, unique case-insensitive names, CHECKs, and `vitola.deleted_at` (soft delete like the others). | DB | M |
| 9 | Med | Add contract tests: make MSW reject the shapes the API rejects (or test against the OpenAPI spec), and add DB-backed router tests as `cigarlog_app`. | UI, API | M |
| 10 | Med | Harden token handling: refetch JWKS on an unknown `kid`, serve stale keys on IdP failure, return 503 instead of 401 when the IdP is down, and reject Keycloak ID tokens used as API tokens (`typ`). | API | S |
| 11 | Med | Reduce duplication: a generic CRUD API client, a page hook and shared table/form components in the UI; one shared router helper in the API. | UI, API | L |
| 12 | Low | Pin dependencies with lockfiles for api and db, and set the `python-jose` floor to 3.4 or later. Set TS `strict` explicitly. Tag images by digest or commit instead of `:latest`. | all | S |

Effort: S under 2h, M half a day, L 1–2 days.

---

## 3. Findings that span layers

These are single issues reported by more than one reviewer, merged here.

| Sev | Issue | Evidence | Failure scenario |
|---|---|---|---|
| High | **`app_user` privileges are wider than the API needs** (DB, API) | `0001_initial_schema.py:104-121`; live ACL `cigarlog_app=arwd`; `0008:59-61` | The UPDATE policy only checks `id = self`, so a mass-assignment or SQL bug lets a member set `role='admin'` on their own row. `WITH CHECK (true)` also allows inserting an admin row. `test_rls.py:176` says "non-role columns", but nothing enforces that. |
| High | **Disabled or deleted users keep access** (DB, API) | `0008:93-102` returns the row regardless; ✔ `deps.py` has no `disabled_at`/`deleted_at` check | An admin disables an abusive user, but that user keeps full access for as long as their IdP token is valid. |
| Med | **The curator rule doesn't match the spec** (UI, API, DB) | ✔ `routers/brands.py:16-18` and its 4 copies check `role != "admin"`; the UI checks `role === 'admin'`; `spec.md:36` and FR-E5 say admin or curator | `./manage.sh curator x` grants a role that does nothing. The catalog has no RLS, so the routers are the only control. |
| Med | **Model drift** (DB, API) | `alembic check`: CITEXT→Text on `app_user.email`, removed `ix_lounge_name`; API copy: `adult_attested_at` nullable, `email` not unique or citext, extra `idp_subject` index | The next autogenerated migration makes email uniqueness case-sensitive, so case variants of an email bypass the 409 takeover guard. ORM inserts fail at the DB. |
| Med | **Catalog integrity relies on the router** (API, DB) | No FK indexes on `cigar` (only `cigar_pkey`); no unique or citext names; no CHECKs; `vitola` is hard-deleted while `cigar.vitola_id` has an FK; cigar create doesn't check FK targets | Deleting a vitola that a cigar uses gives a 500. A bad `brand_id` gives a 500. A cigar can point at a soft-deleted brand. Duplicate brands that differ only in case block the CSV import story. |
| Med | **Tests mock the boundary** (UI, API) | MSW handlers echo request bodies; router tests use a `MagicMock` user and `AsyncMock` DB | Both High UI bugs and every API 500 path pass CI. |
| Low | **Unpinned dependencies** (API, DB, UI) | `pyproject.toml` and `requirements.txt` use `>=` with no lockfile; migrate image is `:latest`; UI is on very new majors (TS 7, Vite 8, Vitest 5, MSW 3, zod 4) | Builds can't be reproduced. A floor-only resolve can pull `python-jose` below 3.4 (CVE-2024-33663/33664). |
| Low | **Docs are stale** (all) | UI README says tokens are held in memory (they're in sessionStorage) and lists the wrong default authority; db test README lists port 5432 and only 4 test files | People make wrong security assumptions, and onboarding is confusing. |

---

## 4. UI (`src/ui`)

### What it does
- Five catalog screens (Lounges, Brands, Factories, Vitolas, Cigars). Each has a table, a create/edit modal and a delete confirmation. Write controls appear only for `role === 'admin'`.
- A Settings screen PATCHes `/v1/me` (display name, unit system, timezone).
- Login and Register redirect to the identity provider (code + PKCE). Register points at Keycloak's `/registrations` endpoint. The app never handles passwords.
- `/callback` completes the sign-in and then hard-navigates to `/settings`. oidc-client-ts stores the user in sessionStorage.
- All API calls go through `fetchWithAuth`, which adds the Bearer token, throws on non-OK responses, and always parses JSON.

### How it is structured
- **Folders:** `auth/`, `api/` (one client per entity), `routes/` (one page per entity), `components/` (layout, sidebar, `ui/` primitives), `tests/`.
- **Routing:** there is no router. `App.tsx` chains `if (path === ...)`, and every navigation is a full page load. `@tanstack/react-router` is installed but never imported.
- **Data:** TanStack Query with flat keys and invalidation after each mutation. Each page passes the token by hand.
- **Forms:** react-hook-form + zod.
- **Duplication:** each entity page follows the same template (`XForm` + `XContent` + `XPage`), about 1,350 LOC of near-copies across 5 pages and 5 clients.
- **Tests:** Vitest + jsdom + RTL + MSW. Pages mock `useAuth`/`RequireAuth`. The Playwright spec is all `fixme`, and there is no `playwright.config`.

### Fragile
| Sev | Where | Issue | Scenario | Fix |
|---|---|---|---|---|
| High | ✔ `api/client.ts:20` | `res.json()` is called on 204 No Content | Every Delete succeeds on the server, but the modal shows "Unexpected end of JSON input", stays open, and the list is never refreshed. | Return `undefined` on 204 or an empty body. Add a confirm-delete test. |
| High | `routes/cigars.tsx:24-31,78-84` | Blank optional fields are sent as `''` to `UUID\|None` / `Decimal\|None` | Creating a cigar with no factory, vitola or MSRP returns 422, shown to the user as raw JSON. The MSW mock echoes the body, so the test passes. | One shared `''→null` helper; `z.string().uuid()` for ids. |
| High | ✔ `components/Sidebar.tsx:61-64` | Logout only calls `removeUser()` | The Keycloak or Cognito SSO session survives. On a shared machine, the next person's "Sign in" logs them in as the previous user. | Call `signoutRedirect()` with `id_token_hint`. |
| High | List queries (e.g. `cigars.tsx:200`); `OidcConfig.ts:13` | `isError` is never read; there's no 401 handling; silent renew is off | After 60 minutes every page shows "No X yet." An admin may think the data is gone. | Handle 401 centrally (remove the user, redirect to login). Render an error state. |
| Med | `brands.tsx:48`, `lounges.tsx:52-59` | Edit sends `''` for cleared fields; Vitolas sends `undefined` | Brands and Lounges store `''` instead of NULL. On Vitolas, clearing a field never clears it on the server. | Use the same helper on update. |
| Med | `App.tsx:12-24` | Hand-rolled routing; unknown paths call `location.replace` during render | Every click reloads the app and refetches `/me`. A mistyped path redirects without warning. | Adopt TanStack Router (already installed) or remove the dependency. |
| Med | `components/ui/FormField.tsx:12` | `<label>` isn't tied to its input | Screen readers announce unlabeled fields. Tests rely on fragile `getAllByRole(...)[0]`. | Link them with `useId()`/`htmlFor`. |
| Med | `api/*.ts`, `client.ts:7` | `unknown` is cast to `T` with no runtime check | API drift (e.g. Decimal sent as a string vs a number) passes typecheck and fails at render. | Parse with zod, or generate types from the OpenAPI spec. |
| Med | `Dockerfile:8-9` | Stock nginx without an SPA fallback; `VITE_*` values baked in at build time; node 20 | Deep links return 404, and the image points at localhost. Unverified, because nothing deploys the UI yet. | Add `try_files ... /index.html`, build args, and node 22. |
| Low | various | Silent localhost defaults in prod builds; form and mutation state persist after the modal closes; Callback runs twice under StrictMode (unverified); a listener leaks; `website` is used as `href` without checking the scheme | Small UX, security and maintenance issues. | Throw on missing `VITE_*` in prod; render modal children only when open; guard Callback with a ref; remove the `addUserUnloaded` listener; allow only `https?://` URLs. |

---

## 5. API (`src/api`)

### What it does
- **Endpoints:**
  - `/healthz` and `/readyz` (no auth)
  - `GET`/`PATCH /v1/me`
  - list/create/patch/delete for lounges, brands, factories, vitolas and cigars (no GET by id)
- **Auth:** OIDC JWT (RS256/ES256) checked against the issuer's JWKS.
  - Keycloak: `aud` must contain `cigarlog`.
  - Cognito: `token_use=access` and `client_id` must match.
  - If the token has no email, the API fetches it from userinfo and requires it to be verified.
- **Users:** each request runs `app_login_upsert()` (SECURITY DEFINER). An email that already belongs to a different subject gets a 409.
- **Identity:** the user id and role are set as GUCs with `set_config(..., true)`, stored in `session.info`, and re-applied by an `after_begin` listener so they survive mid-request commits.
- **Deletes:** soft (`deleted_at`) everywhere except vitola, which is hard-deleted.

### How it is structured
- **Modules:**
  - `main.py`: app factory, CORS, routers
  - `config.py`: settings plus the prod credential check
  - `auth/jwt.py`: token verification; uses sync httpx with module-level caches (300s TTL)
  - `auth/middleware.py`: sets the GUCs
  - `db/session.py`: `RLSSession`
  - `deps.py`: `get_db` and `get_current_user`
- **Request flow:** `HTTPBearer` → `verify_token` → upsert and commit → set identity → handler → session closes and rolls back, so the transaction-local GUCs are gone before the connection returns to the pool.
- **Layering:** five near-identical routers; Pydantic Create/Update/Response schemas over a hand-kept copy of the ORM models.
- **Tests:** `test_auth.py` uses real signed tokens (solid). Router tests mock the user and the DB. The only real-DB test is `test_rls_identity_integration.py`.
- **Container:** two-stage `python:3.12-slim`, runs as a non-root user, no lockfile.

### Fragile (not already listed in section 3)
| Sev | Where | Issue | Scenario | Fix |
|---|---|---|---|---|
| Med | `auth/jwt.py:98-115` | Keycloak tokens are checked only on `aud` | A Keycloak **ID token** (`aud=cigarlog`) is accepted as an API bearer token. Unverified against live Keycloak. | Also require `typ == "Bearer"`. |
| Med | `auth/jwt.py:19-61` | No JWKS refetch on an unknown `kid`; IdP failure returns 401; no lock against parallel refetches | After a key rotation, new tokens fail for up to 5 minutes. During an IdP outage the UI logs everyone out. | Refetch once on an unknown `kid`, serve stale keys, return 503. |
| Med | `routers/*.py` PATCH | `exclude_unset` passes an explicit `null` through | `PATCH {"name": null}` returns 500 (IntegrityError). | `exclude_none`, or non-nullable Update fields. |
| Med | `schemas/*.py` | No limits on length, range or format | `length_inches=1000` causes a `DataError` and a 500. A garbage `timezone` is stored. | `Field(...)` limits; validate the timezone with `zoneinfo`. |
| Low | `deps.py:65-73` | Every request does an upsert and commits | Every read is also a write, and parallel requests from one user contend for the same row lock. | Look the user up first; upsert only when something changed. |
| Low | `routers/health.py:26-29` | The unauthenticated `/readyz` returns `str(exc)` | The DB host and user leak to anyone. | Return a generic message and log the details. |
| Low | `routers/me.py:44` | An enum value is put into SQL with an f-string | Safe only while the schema keeps `Literal`; widening it allows injection. | Use a bound parameter with `CAST`. |
| Low | list handlers | No pagination | After bulk import, every list call returns every row. | `limit`/`offset` with a maximum. |
| Low | `config.py`, `main.py:26-32` | The prod check ignores `CORS_ORIGINS` and `OIDC_ISSUER`; `allow_credentials=True` is set although auth uses bearer tokens | Prod can start with localhost settings and fail in confusing ways. | Validate both and drop `allow_credentials`. |
| Low | `auth/jwt.py:15,143`; `deps.py:32-36` | The userinfo cache never shrinks; `sub` falls back to the email | Memory grows with the number of users; accounts could end up keyed on a mutable email. | Bounded LRU cache; require `sub`. |

---

## 6. DB (`src/db`)

### What it does
- **Tables:**
  - `app_user` (citext email, unique `idp_subject`, role and unit enums)
  - catalog: `lounge`, `brand`, `factory`, `vitola`, `cigar` (brand required; factory and vitola optional)
- **Extensions:** pg_trgm, citext, unaccent, btree_gist.
- **Migrations:** 0001 creates the schema and `app_user` RLS. 0002–0007 add the catalog. 0008 creates the `cigarlog_app` role, its grants and default privileges, and `app_login_upsert`. 0009 creates the `cigarlog_login` owner role and a role-scoped policy.
- **RLS:** only `app_user` has it. The catalog tables don't, although the spec DDL defines catalog policies.

### How it is structured
- **Migrations:** hand-written, numbered and linear, each with a downgrade; roles and extensions are kept on downgrade on purpose. `env.py` requires `DATABASE_URL`.
- **Models:** `src/db/models/` is alembic's target metadata. The API keeps a separate copy.
- **Privileges:** `postgres`/RDS master owns the schema. `cigarlog_app` gets DML only and RLS applies to it. `cigarlog_login` owns the definer function and gets in through a role-scoped policy.
- **Tests:** unit model tests plus integration tests (migrations, RLS, app role, RLS coverage). Each test rolls back via a savepoint. `REQUIRE_DB` turns skips into failures in CI.
- **Running migrations:** `manage.sh migrate` locally, a Postgres service container in CI, and an ECS one-off task on AWS (not wired into a pipeline yet).

### Fragile (not already listed in section 3)
| Sev | Where | Issue | Scenario | Fix |
|---|---|---|---|---|
| Med | `0008:66-73` | `ALTER DEFAULT PRIVILEGES` has no `FOR ROLE` | If migrations ever run as a different role (e.g. the proposed `cigarlog_owner`), new tables get no grants and the API gets "permission denied". DELETE is also granted on every future table, including audit tables. | Add `FOR ROLE <owner>`; grant per table for append-only tables. |
| Med | `0008:93-102` | The upsert sets `adult_attested_at = now()` without collecting attestation; a NULL display name raises a NOT NULL error that the API reports as 409 | The audit trail shows an age attestation that never happened. An IdP with no name claim gets "email already linked". | Make it nullable until attestation is really collected; `coalesce` the name. |
| Med | `0008:34,53-54`; `test_migrations.py:53-63` | 0008 re-sets the cluster-wide role password, defaulting to `CHANGE_ME`; the downgrade test re-runs it | Running bare `pytest` without the env var resets the dev DB's app password, so `./manage.sh api` fails. On RDS the plaintext password may appear in DDL logs (unverified). | Fail when the env var is missing; use a pre-hashed SCRAM password or set it outside migrations. |
| Low | `test_migrations.py:53-59` | Tests downgrade the shared test DB to base | A new test module that assumes the schema is at head can fail depending on file order; parallel runs collide. | Session-scoped `upgrade head` in conftest. |
| Low | `0009:49,64-69` | `GRANT cigarlog_login TO CURRENT_USER` is never revoked on downgrade | Stale membership on RDS. | Revoke it in the downgrade. |
| Low | `conftest.py:20` | A fallback test URL with a literal dev password is committed | Contradicts the ".env only" rule. | Require `TEST_DB_URL`. |
| Low | `0001:56-58` | `catalog_status` includes `archived`, which isn't in the spec, and nothing uses the enum yet | Removing an enum value later is painful. | Align with the spec now. |
| Low | all tables | No trigger maintains `updated_at` | Raw-SQL updates (e.g. `manage.sh promote`) leave it stale. | Add a `BEFORE UPDATE` trigger. |
| Low | `0004`–`0007` vs spec | Flat `cigar` table instead of the spec's company/line/blend/product/size model | Moving to the spec model later is a data migration, not an additive change. | Write an ADR, or accept the divergence explicitly. |

---

## 7. Strengths worth keeping

- **Auth:** code + PKCE redirect only; no password handling in the app; the API rejects ID tokens and foreign clients (tested with real signed tokens).
- **Login:** the upsert never rebinds an email to a new subject. Its owner is a NOLOGIN role without BYPASSRLS, admitted by a narrow policy, with a pinned `search_path`.
- **RLS identity:** bound `set_config(..., true)`, fails closed, survives commits, and is proven against a real DB as `cigarlog_app`.
- **Guardrails:** `test_rls_coverage.py` covers transitive per-user tables, policies, views and definer functions. CI's `REQUIRE_DB` prevents silent skips. The prod credential check refuses dev and superuser DB URLs.
- **Code base:** thin, consistent API client and TanStack Query usage in the UI; linear, reversible migrations; non-root container.

---

## 8. Decisions needed

1. **Curator rule:** may curators write the catalog (spec: yes; code: no)?
2. **Catalog RLS:** implement the spec's catalog policies now, or record that it's deferred and the routers are the only control?
3. **Catalog model:** keep the flat `cigar` table, or move toward the spec's company/line/blend/product/size model before the CSV import story?
4. **Age attestation:** collect it for real, or make `adult_attested_at` nullable until it is?
5. **UI routing:** adopt TanStack Router (already a dependency) or remove it?
