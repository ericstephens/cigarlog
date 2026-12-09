# cigarlog — Database Layer

This directory owns all PostgreSQL schema definitions, Alembic migrations, SQLAlchemy
ORM models, and the pytest suite that validates them.

## Prerequisites

- Python 3.12+
- PostgreSQL 16 (via podman-compose — see below)
- `psycopg2-binary` (or the system `libpq-dev` + `psycopg2`)

## Local infrastructure

Postgres runs inside a Podman-managed container.  OpenTofu (`tofu`) provisions the
local compose stack.  From the repo root:

```bash
tofu init
tofu apply -target=module.local_infra   # starts podman-compose with postgres
```

After that a Postgres instance is reachable at `127.0.0.1:5433` with:

| Setting  | Value                |
|----------|----------------------|
| user     | `postgres`           |
| password | `POSTGRES_PASSWORD` in repo-root `.env` |
| database | `cigarlog_db`        |

The test suite uses a separate `cigarlog_test_db` database on the same host
(created automatically; override with `TEST_DB_URL`).

## Database roles

| Role | Created by | Purpose |
|------|------------|---------|
| `postgres` (or RDS master) | server | Owns the schema; runs migrations. |
| `cigarlog_app` | 0008 | The API's login. `NOSUPERUSER NOBYPASSRLS`, DML only, so RLS applies. Password from `CIGARLOG_APP_DB_PASSWORD` at migrate time (default `CHANGE_ME`). |
| `cigarlog_login` | 0009 | `NOLOGIN`. Owns the `SECURITY DEFINER` function `app_login_upsert()`; reaches `app_user` through a policy scoped to it. |

Roles are server-wide, not per-database. Downgrading 0008/0009 revokes their
privileges and drops the function/policy but **does not drop the roles**: they
may hold privileges in other databases on the same server (e.g. dev and test).
Drop them manually if needed: `DROP OWNED BY cigarlog_app; DROP ROLE cigarlog_app;`
in every database that references them.

## Install Python dependencies

```bash
cd src/db
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Apply migrations

```bash
# from src/db/
alembic upgrade head
```

To roll back all migrations:

```bash
alembic downgrade base
```

## Run tests

Unit tests (no DB required):

```bash
pytest src/db/tests/
```

Integration tests (require the test DB to be running):

```bash
pytest src/db/tests/ -m integration
```

Integration tests are automatically skipped when the database is unreachable, so a
plain `pytest` run is always safe in CI environments without Postgres.
