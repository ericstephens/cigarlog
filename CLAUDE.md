# cigarlog

Multi-user cigar log: React SPA → FastAPI → PostgreSQL (RLS). OIDC auth (Keycloak locally, Cognito on AWS). Infra in OpenTofu.

## Layout

| Path | What |
|---|---|
| `src/db/` | Alembic migrations, SQLAlchemy models (migration-side), db tests |
| `src/api/` | FastAPI app. `app/db/models.py` is a **second copy** of the models — keep in sync with `src/db/models/` |
| `src/ui/` | React 19 + Vite + TS. Routes in `src/routes/`, API clients in `src/api/`, MSW mocks in `src/tests/mocks/handlers.ts` |
| `src/infra/` | OpenTofu for AWS (Cognito, ECS, RDS, ALB, SES, Secrets Manager) |
| `keycloak/` | Local dev realm (dev user `admin@cigarlog.local`) |
| `docs/spec.md` | Requirements + ADRs. Read the section you need, not the whole file |
| `docs/spec-appendix-a.md` | Reference DDL and ER diagram |
| `backlog.md` | Open stories, security and tech-debt items |

## Commands (run from repo root)

First run: `cp .env.example .env` (local dev credentials; read by podman-compose and manage.sh).

- `./manage.sh start` / `stop` — whole app in the background (containers, migrations, API, UI); all output appended to `logs/dev.log`
- `./manage.sh up` / `down` / `ps` / `logs` — local stack (podman-compose: postgres :5433, keycloak :8081)
- `./manage.sh migrate` — alembic upgrade head
- `./manage.sh api` / `ui` — run API (:8000) / UI (:5173)
- `./manage.sh test` — all suites (infra validate, db, api, ui). Run before every commit
- `./manage.sh users | promote | demote | curator <email>` — role management
- `./manage.sh infra:*` — OpenTofu. Needs `source src/infra/localENV` (copy from `localENV.example`)

Component tests: `src/db` and `src/api` use `.venv/bin/pytest tests/`; `src/ui` uses `npm test`.
DB integration tests auto-skip if Postgres is down — a green run without the stack proves little.

## Database rules (non-negotiable)

- The API connects as `cigarlog_app` (NOBYPASSRLS). Migrations run as `postgres`/RDS master. See `src/db/README.md`.
- Identity reaches Postgres through GUCs `app.current_user_id` / `app.current_role`, set per transaction by the `after_begin` listener in `src/api/app/auth/middleware.py`.
- Every table with a FK to `app_user` must `ENABLE` + `FORCE ROW LEVEL SECURITY` with policies. `src/db/tests/test_rls_coverage.py` enforces this.
- RLS is defense in depth, not the only check. Routers still authorize (`_require_admin`, ownership filters).
- Never edit an applied migration; add a new numbered one (`NNNN_description.py`, `down_revision` = previous).

## Workflows

- New table / entity end to end: use the `add-entity` skill.
- Before committing auth, RLS, migration, infra or secrets changes: run the `security-reviewer` agent.

## Conventions

- Roles: `member`, `curator`, `admin`. Catalog writes are admin/curator only.
- Secrets never in git. Local env files: `.env`, `src/infra/localENV`, `src/api/.env`, `src/ui/.env.local` (all ignored; templates end in `.example`).
- The API refuses dev-default credentials unless `APP_ENV=dev` (`app/config.py`). `manage.sh api`, compose and API tests set it.
- Commit per logical change; message says why.
