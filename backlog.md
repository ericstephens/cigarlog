# Consolidated Backlog — cigarlog

Identifier format: `<DOMAIN>-<NNN>` — stable, priority-agnostic. Use in commit messages (e.g., `SEC-002: set real localENV values`). Priority is a separate column.

---

## AWS deployment blockers (must do before any AWS deploy)

| ID      | Priority | Summary                                                                                    |
| ------- | -------- | ------------------------------------------------------------------------------------------ |
| SEC-001 | P0       | Apply infra against emulator (`secrets.tf`, migrate task); confirm Secrets Manager support |
| SEC-002 | P0       | Set real `src/infra/localENV` values (currently copied from another project)               |
| SEC-003 | P0       | Verify migration 0009 on real RDS (non-superuser ownership hand-off)                       |
| SEC-004 | P0       | Build/push/run migrate image; add `manage.sh` command; fold into CI pipeline (US-DEV-03)   |

---

## Critical user-facing bugs

| ID     | Priority | Summary                                                                              |
| ------ | -------- | ------------------------------------------------------------------------------------ |
| UI-001 | P1       | DELETE 204 breaks UI — `fetchWithAuth` calls `res.json()` on 204 No Content          |
| UI-002 | P1       | Blank optional fields sent as `''` instead of `null` → 422 (cigars, brands, lounges) |
| UI-003 | P1       | Logout doesn't end IdP session — SSO survives on shared machines                     |
| UI-004 | P1       | No 401 handling — token expiry shows empty lists instead of redirect to login        |

---

## Critical auth/role gaps

| ID       | Priority | Summary                                                                                    |
| -------- | -------- | ------------------------------------------------------------------------------------------ |
| AUTH-001 | P1       | Curators can't write catalog — routers/UI check `role === 'admin'` only (spec FR-E5)       |
| AUTH-002 | P1       | Disabled/deleted users keep access — `app_login_upsert` ignores `disabled_at`/`deleted_at` |
| AUTH-003 | P1       | `app_user` privileges too wide — can self-promote via UPDATE on `role`/`trusted` columns   |

---

## Security review: verify/small fixes

| ID      | Priority | Summary                                                                                                                 |
| ------- | -------- | ----------------------------------------------------------------------------------------------------------------------- |
| SEC-010 | P2       | Keycloak dev user changed — old user in `keycloak_data` volume; `podman volume rm` to re-import                         |
| SEC-011 | P2       | Compose API + mock OIDC — verify `aud` contains `cigarlog` or point at Keycloak                                         |
| SEC-012 | P2       | Keycloak realm changes don't re-import — need admin API or volume rm; `cigarlog-audience` mapper added 2026-12-08       |
| SEC-013 | P2       | Real email verification (US-ACC-04) — configure SMTP + `verifyEmail=true`; consider `email_verified` on Keycloak tokens |
| SEC-014 | P2       | `tofu fmt` on `src/infra/cognito.tf` — formatting drift, `tofu fmt -check` fails                                        |

---

## Data integrity & model drift

| ID       | Priority | Summary                                                                                                                 |
| -------- | -------- | ----------------------------------------------------------------------------------------------------------------------- |
| DATA-001 | P2       | Catalog has no RLS policies — only `app_user` protected; spec Appendix A defines catalog policies                       |
| DATA-002 | P2       | Model drift: DB migrations vs API models — `alembic check` fails (citext, indexes, nullable, unique)                    |
| DATA-003 | P2       | Catalog integrity relies on routers only — no FK indexes, unique/citext names, CHECK constraints, soft-delete on vitola |
| DATA-004 | P2       | Tests mock the boundary — MSW echoes, router tests mock user+DB; add contract tests + DB-backed tests as `cigarlog_app` |
| DATA-005 | P2       | No pagination on list endpoints — add cursor pagination (`limit`, `cursor`) per spec §7                                 |

---

## Auth hardening

| ID       | Priority | Summary                                                                                         |
| -------- | -------- | ----------------------------------------------------------------------------------------------- |
| AUTH-010 | P2       | Keycloak ID tokens accepted as API tokens — require `typ == "Bearer"` (reject `typ == "ID"`)    |
| AUTH-011 | P2       | No JWKS refetch on unknown `kid` — refetch once, serve stale on IdP failure, return 503 not 401 |
| AUTH-012 | P2       | Userinfo cache unbounded — use bounded LRU                                                      |
| AUTH-013 | P2       | `sub` falls back to email — email mutable; require `sub`                                        |

---

## API validation & errors

| ID      | Priority | Summary                                                                                              |
| ------- | -------- | ---------------------------------------------------------------------------------------------------- |
| API-001 | P2       | PATCH `exclude_unset` passes explicit `null` → 500; use `exclude_none` or non-nullable Update fields |
| API-002 | P2       | No field limits/ranges in schemas — add `Field` limits, validate timezone with `zoneinfo`            |
| API-003 | P2       | Every request upserts + commits — read is a write; look up user first, upsert only when changed      |
| API-004 | P2       | `/readyz` leaks DB details — return generic message, log details                                     |
| API-005 | P2       | Enum value in f-string (`me.py:44`) — use bound parameter with `CAST`                                |
| API-006 | P2       | Prod check ignores `CORS_ORIGINS` and `OIDC_ISSUER` — validate both; drop `allow_credentials=True`   |

---

## DB migration hygiene

| ID     | Priority | Summary                                                                                                          |
| ------ | -------- | ---------------------------------------------------------------------------------------------------------------- |
| DB-001 | P2       | `ALTER DEFAULT PRIVILEGES` missing `FOR ROLE` — add `FOR ROLE <owner>`; grant per table for append-only          |
| DB-002 | P2       | `app_login_upsert` sets `adult_attested_at = now()` without attestation — make nullable until real collection    |
| DB-003 | P2       | Migration 0008 re-sets role password defaulting to `CHANGE_ME` — fail when env var missing; use pre-hashed SCRAM |
| DB-004 | P2       | Downgrade test runs against shared test DB — session-scoped `upgrade head` in conftest                           |
| DB-005 | P2       | `GRANT cigarlog_login TO CURRENT_USER` never revoked on downgrade — add revoke in downgrade                      |
| DB-006 | P2       | Fallback test URL with literal dev password committed — require `TEST_DB_URL`                                    |
| DB-007 | P2       | `catalog_status` enum includes `archived` not in spec — align now (removing later is painful)                    |
| DB-008 | P2       | No trigger maintains `updated_at` — add `BEFORE UPDATE` trigger                                                  |
| DB-009 | P2       | Flat `cigar` table vs spec normalized model — write ADR accepting divergence or plan migration before CSV import |

---

## Design follow-ups from security review

| ID      | Priority | Summary                                                                                  |
| ------- | -------- | ---------------------------------------------------------------------------------------- |
| SEC-020 | P3       | RLS for per-user tables — every new table needs `ENABLE` + `FORCE RLS` + policies + test |
| SEC-021 | P3       | Know limits of RLS — GUC set by app; catches app bugs, not SQL execution attacker        |
| SEC-022 | P3       | One transaction per request (optional) — cleaner than `after_begin` re-applying identity |
| SEC-023 | P3       | Blocking HTTP in async path — `jwt.py` uses sync `httpx.get`; switch to `AsyncClient`    |
| SEC-024 | P3       | Cognito email via token (optional) — pre-token Lambda puts `email` in access token       |
| SEC-025 | P3       | Dedicated schema-owner role — `cigarlog_owner` owns schema, master creds not routine     |

---

## Test hygiene

| ID       | Priority | Summary                                                                                                    |
| -------- | -------- | ---------------------------------------------------------------------------------------------------------- |
| TEST-001 | P3       | Router unit tests: `coroutine never awaited` warnings — use `MagicMock` for sync session methods           |
| TEST-002 | P3       | Alembic `path_separator` deprecation warning in `src/db/alembic.ini`                                       |
| TEST-003 | P3       | `src/db/requirements.txt` mixes runtime + test deps — split to `requirements.txt` / `requirements-dev.txt` |

---

## Low: dependencies & ops

| ID      | Priority | Summary                                                                                                                             |
| ------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| OPS-001 | P3       | Unpinned dependencies — pin with lockfiles; `python-jose` ≥3.4 (CVE-2024-33663/33664); tag images by digest                         |
| OPS-002 | P3       | Docs stale — UI README (tokens in sessionStorage, wrong authority), DB test README (port 5432, 4 test files)                        |
| OPS-003 | P3       | Hand-rolled routing in UI — `App.tsx` chains `if (path)`; TanStack Router installed but unused                                      |
| OPS-004 | P3       | Form accessibility — `<label>` not tied to input in `FormField.tsx`; link with `useId()`/`htmlFor`                                  |
| OPS-005 | P3       | UI Dockerfile issues — stock nginx no SPA fallback; `VITE_*` baked at build; node 20 → 22                                           |
| OPS-006 | P3       | Silent localhost defaults in prod builds — form state persists, Callback runs twice, listener leaks, `website` href no scheme check |

---

## Spec implementation gaps (MVP per spec.md §2)

### Accounts & Access (FR-A)

| ID         | Priority | Summary                                                                                                        |
| ---------- | -------- | -------------------------------------------------------------------------------------------------------------- |
| SPEC-A-002 | P4       | 21+ attestation at sign-up (stored with timestamp) — currently `adult_attested_at` set without collection      |
| SPEC-A-004 | P4       | Export all personal data / delete account — deletion removes private data, catalog contributions stay detached |
| SPEC-A-005 | P4       | Profile settings (display name, unit system, timezone) — partially done via `/v1/me` PATCH                     |

### Catalog Browse & Search (FR-C)

| ID         | Priority | Summary                                                                                                                                    |
| ---------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| SPEC-C-001 | P4       | Browse hierarchy company → brand → line → blend → product with breadcrumbs                                                                 |
| SPEC-C-002 | P4       | Product page with full blend details (wrapper, binder, all fillers, strength, dimensions, vitola, factories, release type, years, sources) |
| SPEC-C-003 | P4       | Typo-tolerant search across brand, line, vitola, aliases (trigram + full-text)                                                             |
| SPEC-C-004 | P4       | Filter by wrapper/binder/filler country, varietal, wrapper color, strength, ring gauge, length, factory, company, release type             |
| SPEC-C-005 | P4       | Factory page listing lines/brands made there with dates                                                                                    |
| SPEC-C-006 | P4       | Verification status per blend component (verified/reported/unverified) with distinct styling                                               |
| SPEC-C-007 | P4       | Compare 2-4 products side by side (v1.1)                                                                                                   |

### Catalog Contribution & Curation (FR-E)

| ID         | Priority | Summary                                                                                                         |
| ---------- | -------- | --------------------------------------------------------------------------------------------------------------- |
| SPEC-E-001 | P4       | Guided flow to add company, brand, factory, line, blend, size, product — new entries pending, usable by creator |
| SPEC-E-002 | P4       | Similar-name detection (trigram + aliases) before creating                                                      |
| SPEC-E-003 | P4       | Blend editor (1 wrapper, 1 binder, repeatable filler list) — drafts incomplete; submit requires all three       |
| SPEC-E-004 | P4       | Source URL required per contribution; unverified without source                                                 |
| SPEC-E-005 | P4       | Curator queue (pending by type/age, diff view, approve/reject/edit-approve)                                     |
| SPEC-E-006 | P4       | Merge duplicates (repoint all FKs including smoke logs, merge_map, audit_log)                                   |
| SPEC-E-007 | P4       | Archive/discontinue approved records, never delete                                                              |
| SPEC-E-008 | P4       | Member change requests to approved records (curator reviews)                                                    |
| SPEC-E-009 | P4       | Per-record change history (who, what, when)                                                                     |

### Smoke Log (FR-L)

| ID         | Priority | Summary                                                                                                                                                                                                      |
| ---------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| SPEC-L-001 | P4       | Create/edit/delete log entries; product search/pick; date/rating/notes; optional time/perceived strength/retailer; log against pending product; "smoke again"; history with filters; daily driver + note ref |
| SPEC-L-008 | P4       | Offline capture with queue + sync (v1.1)                                                                                                                                                                     |
| SPEC-L-009 | P4       | Attach photo to entry or product contribution (v1.1)                                                                                                                                                         |

### Statistics (FR-T)

| ID         | Priority | Summary                                                                                                         |
| ---------- | -------- | --------------------------------------------------------------------------------------------------------------- |
| SPEC-T-001 | P4       | Counts over time (month/year) by brand, line, factory                                                           |
| SPEC-T-002 | P4       | Average rating by wrapper country/varietal/color, binder country, filler country, strength, ring gauge, factory |
| SPEC-T-003 | P4       | Top-rated / most-smoked lists with date filter                                                                  |
| SPEC-T-004 | P4       | Sample size on every average; <3 marked low-confidence                                                          |
| SPEC-T-005 | P4       | Maker-stated vs perceived strength per product and overall (v1.1)                                               |

### Import & Export (FR-I)

| ID         | Priority | Summary                                                                                |
| ---------- | -------- | -------------------------------------------------------------------------------------- |
| SPEC-I-001 | P4       | Personal import from YAML/CSV/JSON with dry run (matches, ambiguities, errors per row) |
| SPEC-I-002 | P4       | Unmatched rows → pending catalog entries from import screen                            |
| SPEC-I-003 | P4       | Export personal log as YAML/CSV/JSON that re-imports losslessly                        |
| SPEC-I-004 | P4       | Idempotent imports (same file twice = no duplicates)                                   |
| SPEC-I-005 | P4       | Curator/admin bulk catalog import to staging, validation report, approve batch         |
| SPEC-I-006 | P4       | Export approved catalog as JSON/CSV (v1.1)                                             |

### Administration (FR-D)

| ID         | Priority | Summary                                               |
| ---------- | -------- | ----------------------------------------------------- |
| SPEC-D-001 | P4       | Admin user list, role assignment, disable accounts    |
| SPEC-D-002 | P4       | Admin audit log view/filter                           |
| SPEC-D-003 | P4       | Report incorrect catalog entry → curator queue (v1.1) |

### Humidor & Inventory (FR-V) — v1.1

| ID         | Priority | Summary                                          |
| ---------- | -------- | ------------------------------------------------ |
| SPEC-V-001 | P4       | Storage units (name, target humidity, capacity)  |
| SPEC-V-002 | P4       | Quantity per product per unit with acquired date |
| SPEC-V-003 | P4       | Optionally decrement stock on smoke log          |

### Data Model (spec §4 / Appendix A) — NOT IMPLEMENTED

| ID          | Priority | Summary                                                                                                                                                                                                                                                                        |
| ----------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| SPEC-DM-001 | P4       | Layer 1 vocabularies: country, growing_region, leaf_varietal, leaf_color, leaf_priming, shape, strength_level, release_type                                                                                                                                                    |
| SPEC-DM-002 | P4       | Layer 2 catalog: company, brand (unique name+owner), factory (place), line, line_factory (dated M:N), blend, blend_component (wrapper/binder/filler), leaf (reusable), size, product (blend+size+vitola_name), retailer, source, aliases, source links                         |
| SPEC-DM-003 | P4       | Layer 3 private: smoke_log, user_product, tag, smoke_log_tag                                                                                                                                                                                                                   |
| SPEC-DM-004 | P4       | Layer 4 governance: merge_map, audit_log, import_batch/row, change_request                                                                                                                                                                                                     |
| SPEC-DM-005 | P4       | Integrity rules: approved blend has 1W/1B/≥1F; approved can't ref pending/rejected; approved archived/merged never deleted; merge fn repoints FKs + writes merge_map/audit_log; reformulation = new blend row; strength vs perceived strength separation; RLS visibility rules |

---

## Architecture decisions needed

| ID       | Priority | Question                                                                                                                        |
| -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------- |
| ARCH-001 | P5       | Curator rule: may curators write the catalog? (Spec: yes; Code: no)                                                             |
| ARCH-002 | P5       | Catalog RLS: implement spec's catalog policies now, or defer and document routers as only control?                              |
| ARCH-003 | P5       | Catalog model: keep flat `cigar` table, or migrate toward spec's company/line/blend/product/size before CSV import (US-CAT-01)? |
| ARCH-004 | P5       | Age attestation: collect for real, or make `adult_attested_at` nullable until implemented?                                      |
| ARCH-005 | P5       | UI routing: adopt TanStack Router (already a dependency) or remove it?                                                          |

---

## Original user stories

| ID         | Priority | Summary                                                                                                                               |
| ---------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| US-CAT-001 | —        | As an admin/elevated user, I can import catalog and lounge information via a CSV file                                                 |
| US-EVT-001 | —        | As an admin/elevated user, I can add events (e.g., Rocky's Little Big Smoke) and associate with a particular lounge or other location |
| US-DEV-001 | —        | As a devops/PO, I can continually release software via a devops pipeline                                                              |
| US-ACC-001 | —        | As a non-elevated user, I can register for an account and be validated via an email confirmation                                      |
| US-OTH-001 | —        | ... (item 5 truncated in source)                                                                                                      |

---

## Priority legend

| Level | Meaning                                                                        |
| ----- | ------------------------------------------------------------------------------ |
| P0    | Blockers for AWS deployment                                                    |
| P1    | Critical bugs / auth gaps — user-facing breakage or privilege escalation       |
| P2    | High-value fixes — data integrity, auth hardening, API correctness, DB hygiene |
| P3    | Design follow-ups, test hygiene, dependencies, ops                             |
| P4    | Spec implementation gaps (MVP)                                                 |
| P5    | Architecture decisions needed                                                  |
| —     | Original user stories (unprioritized in source)                                |