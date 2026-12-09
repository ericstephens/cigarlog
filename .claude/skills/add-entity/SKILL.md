---
name: add-entity
description: Add a new table/entity to cigarlog end to end — migration, both model copies, schema, router, UI client, UI page, MSW mocks, tests. Use when the user asks to add a new entity, table, resource, or CRUD screen (e.g. tastings, humidor, events).
---

# Add Entity

Canonical example: **vitola** (catalog, admin-write). Read its files before writing; copy their shape.

## Step 0: Classify (ask the user if unclear)

1. **Catalog** (shared reference data, admin/curator writes) — like vitola, brand, factory.
2. **Per-user** (rows owned by a user, FK to `app_user`) — tastings, humidor. Read `references/per-user-rls.md` now.

Confirm with the user: table name, columns + types, nullability, FKs, who may write.

## Step 1: Database (`src/db/`)

1. Find the latest migration: `ls src/db/migrations/versions/`. New file `NNNN_add_<entity>.py`, `down_revision` = previous number.
2. Columns: `id UUID pk`, domain columns, `created_at`/`updated_at TIMESTAMP(timezone=True) server_default now()`. Pattern: `0006_add_vitola.py`.
3. Per-user: add RLS in the same migration (see reference).
4. Model: `src/db/models/<entity>.py`, export in `src/db/models/__init__.py`.
5. Test: `src/db/tests/test_<entity>_model.py` (pattern: `test_vitola_model.py`).

## Step 2: API (`src/api/`)

1. Add the model to `app/db/models.py` — must match the db model exactly.
2. Schemas `app/schemas/<entity>.py`: `Create`, `Update` (all optional), `Response` (`from_attributes`).
3. Router `app/routers/<plural>.py`, prefix `/v1/<plural>`. Pattern: `routers/vitolas.py`.
   - Catalog: list for any user; create/update/delete call `_require_admin`.
   - Per-user: set `user_id = current_user.id` on create; never accept `user_id` from the body; filter by owner in queries even though RLS also does.
   - `update`: `model_dump(exclude_unset=True)`, set `updated_at`.
4. Register in `app/main.py` (`include_router`).
5. Tests `tests/test_<plural>.py` (pattern: `test_vitolas.py`): list, create, update, delete, 404, 403 for non-admin (catalog) or cross-user access (per-user). Use `MagicMock` for sync session methods (`db.add`), `AsyncMock` only for awaited ones.

## Step 3: UI (`src/ui/src/`)

1. Client `api/<plural>.ts` (pattern: `api/vitolas.ts`).
2. Page `routes/<plural>.tsx` (pattern: `routes/vitolas.tsx`).
3. Wire: `App.tsx` route, `components/Sidebar.tsx` nav entry.
4. Mocks: add `mock<Plural>` + handlers in `tests/mocks/handlers.ts`.
5. Test `tests/unit/<Plural>Page.test.tsx` (pattern: `VitolasPage.test.tsx`).

## Step 4: Verify

1. `./manage.sh up && ./manage.sh migrate` — migration applies.
2. `./manage.sh test` — all green. Confirm db integration tests **ran** (not skipped); `test_rls_coverage.py` must pass.
3. Per-user entity: run the `security-reviewer` agent on the diff.
4. Commit db, api, ui as one commit per entity unless the user wants otherwise.
