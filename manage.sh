#!/usr/bin/env bash
# manage.sh — dev + infra helper for cigarlog
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE="podman-compose -f $REPO_ROOT/podman-compose.yml"
INFRA_DIR="$REPO_ROOT/src/infra"
DB_DIR="$REPO_ROOT/src/db"
API_DIR="$REPO_ROOT/src/api"
UI_DIR="$REPO_ROOT/src/ui"
# Local dev credentials live in $REPO_ROOT/.env (gitignored; copy .env.example).
if [[ -f "$REPO_ROOT/.env" ]]; then
  set -a; source "$REPO_ROOT/.env"; set +a
fi
_need_env() {
  local v missing=0
  for v in POSTGRES_PASSWORD CIGARLOG_APP_DB_PASSWORD KEYCLOAK_ADMIN KEYCLOAK_ADMIN_PASSWORD; do
    if [[ -z "${!v:-}" ]]; then echo "Error: $v not set. cp .env.example .env" >&2; missing=1; fi
  done
  [[ $missing -eq 0 ]] || exit 1
}
case "${1:-help}" in help|-h|--help|install) ;; *) _need_env ;; esac
_urlenc() { python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"; }
PG_PW_ENC="$(_urlenc "${POSTGRES_PASSWORD:-}")"
APP_PW_ENC="$(_urlenc "${CIGARLOG_APP_DB_PASSWORD:-}")"
MIGRATE_DB_URL="postgresql+psycopg2://postgres:${PG_PW_ENC}@127.0.0.1:5433/cigarlog_db"
APP_DB_URL="postgresql+asyncpg://cigarlog_app:${APP_PW_ENC}@127.0.0.1:5433/cigarlog_db"
# Test suites: point at the test DB with the same local credentials.
export TEST_DB_URL="${TEST_DB_URL:-postgresql+psycopg2://postgres:${PG_PW_ENC}@127.0.0.1:5433/cigarlog_test_db}"
export APP_TEST_DB_URL="${APP_TEST_DB_URL:-postgresql+asyncpg://cigarlog_app:${APP_PW_ENC}@127.0.0.1:5433/cigarlog_test_db}"

cmd="${1:-help}"
shift || true

# ── Helpers ──────────────────────────────────────────────────────────────────

_require_tofu() {
  if ! command -v tofu &>/dev/null; then
    echo "Error: 'tofu' (OpenTofu) not found in PATH" >&2
    exit 1
  fi
}

_psql() {
  # Run psql inside the running postgres container (no local psql needed).
  podman exec -i cigarlog_postgres_1 \
    psql -U postgres -d cigarlog_db "${@}"
}

_require_psql() {
  if ! podman inspect cigarlog_postgres_1 &>/dev/null; then
    echo "Error: postgres container not running. Run './manage.sh up' first." >&2
    exit 1
  fi
}

_tofu_output() {
  cd "$INFRA_DIR"
  tofu output -raw "$1" 2>/dev/null || echo ""
}

_env_file() {
  # Writes .env files for api and ui from tofu outputs (Cognito mode)
  local issuer client_id
  issuer=$(_tofu_output cognito_issuer)
  client_id=$(_tofu_output cognito_client_id)

  if [[ -z "$issuer" || -z "$client_id" ]]; then
    echo "Error: tofu outputs not available. Run './manage.sh infra:apply' first." >&2
    exit 1
  fi

  cat > "$API_DIR/.env" <<EOF
DATABASE_URL=$APP_DB_URL
OIDC_ISSUER=$issuer
JWT_AUDIENCE=$client_id
DEBUG=false
EOF

  cat > "$UI_DIR/.env.local" <<EOF
VITE_OIDC_AUTHORITY=$issuer
VITE_OIDC_CLIENT_ID=$client_id
VITE_OIDC_SIGNUP_ENDPOINT=
VITE_API_BASE_URL=http://localhost:8000
EOF

  echo "Wrote $API_DIR/.env"
  echo "Wrote $UI_DIR/.env.local"
}

# ── Commands ─────────────────────────────────────────────────────────────────

# Run pytest in a component dir, preferring its project venv (.venv) so globally
# installed pytest plugins (e.g. pytest-postgresql without libpq) don't interfere.
#   api: python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
#   db:  python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
_pytest() {
  local dir="$1"; shift
  if [ -x "$dir/.venv/bin/pytest" ]; then
    (cd "$dir" && .venv/bin/pytest tests/ "$@")
  else
    (cd "$dir" && pytest tests/ "$@")
  fi
}

# Put a component's project venv (if it has one) first on PATH.
_use_venv() {
  if [[ -d "$1/.venv/bin" ]]; then export PATH="$1/.venv/bin:$PATH"; fi
}

# ── Background stack (start / stop) ──────────────────────────────────────────
# Must run on the bash 3.2 that ships with macOS: no setsid, mapfile, wait -n, etc.

LOG_DIR="$REPO_ROOT/logs"
DEV_LOG="$LOG_DIR/dev.log"

# Append stdin to the shared log, each line tagged with its source. Ignores TERM so
# it can still record a process's shutdown output; it ends when its input closes.
_log_as() {
  trap '' TERM INT HUP
  local line
  while IFS= read -r line || [[ -n "$line" ]]; do
    printf '%-10s| %s\n' "$1" "$line" >> "$DEV_LOG"
  done
}

# _bg <name> <command...>: run in the background, detached from the terminal, in its
# own process group (set -m), so stop can also end reloaders and other children.
_bg() {
  local name="$1"; shift
  set -m
  ( trap '' HUP; "$@" 2>&1 | _log_as "$name" ) </dev/null >/dev/null 2>&1 &
  echo "$!" > "$LOG_DIR/$name.pid"
  set +m
}

# Prints the process group id if <name> is running. The command check guards against
# a stale pid file whose number now belongs to some other program (e.g. after a reboot).
_bg_pid() {
  local pid
  [[ -f "$LOG_DIR/$1.pid" ]] || return 1
  pid="$(cat "$LOG_DIR/$1.pid")"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  ps -p "$pid" -o command= 2>/dev/null | grep -q 'manage\.sh' || return 1
  echo "$pid"
}

_bg_stop() {
  local pid i
  if pid="$(_bg_pid "$1")"; then
    kill -TERM -- "-$pid" 2>/dev/null || true
    for i in 1 2 3 4 5 6 7 8 9 10; do
      kill -0 -- "-$pid" 2>/dev/null || break
      sleep 1
    done
    kill -KILL -- "-$pid" 2>/dev/null || true
  fi
  rm -f "$LOG_DIR/$1.pid"
}

_stop_all() {
  local name
  for name in ui api; do _bg_stop "$name"; done
  # Containers go down before their log followers, so shutdown output is logged.
  $COMPOSE down 2>&1 | _log_as compose || true
  for name in keycloak postgres; do _bg_stop "$name"; done
}

# _start_failed <message> <source>: show that source's last log lines, not its neighbours'.
_start_failed() {
  echo "Error: $1" >&2
  echo "Last $2 lines in $DEV_LOG:" >&2
  grep "^$2 " "$DEV_LOG" | tail -n 20 >&2 || true
  echo "Whatever did start is still running. Clean up: ./manage.sh stop" >&2
  exit 1
}

# _wait_for <label> <seconds> <background name or ""> <command...>
_wait_for() {
  local label="$1" end=$((SECONDS + $2)) name="$3"; shift 3
  printf '  %-10s ' "$label"
  until "$@" >/dev/null 2>&1; do
    if [[ -n "$name" ]] && ! _bg_pid "$name" >/dev/null; then
      echo "failed"; _start_failed "$label exited while starting." "$label"
    fi
    if (( SECONDS >= end )); then
      echo "failed"; _start_failed "$label was not ready in time." "$label"
    fi
    sleep 1
  done
  echo "ready"
}

# curl exit code 7 = nothing is listening.
_port_in_use() {
  local rc=0
  curl -s -o /dev/null --noproxy localhost --max-time 2 "http://localhost:$1/" || rc=$?
  [[ $rc -ne 7 ]]
}

_http_ok() { curl -sf -o /dev/null --noproxy localhost --max-time 5 "$1"; }

# Postgres in the container, over TCP: during first-time init it answers only on its socket.
_pg_ready() { $COMPOSE exec -T postgres pg_isready -h 127.0.0.1 -U postgres -d cigarlog_db; }

_start_preflight() {
  local tool port
  for port in 8000 5173; do
    if _port_in_use "$port"; then
      echo "Error: port $port is already in use. Stop that program first (is './manage.sh api' or 'ui' open in a terminal?)." >&2
      exit 1
    fi
  done
  if ! (_use_venv "$DB_DIR"; command -v alembic) >/dev/null \
    || ! (_use_venv "$API_DIR"; command -v uvicorn) >/dev/null \
    || [[ ! -d "$UI_DIR/node_modules" ]]; then
    echo "Error: dependencies are missing. Run './manage.sh install' first." >&2
    exit 1
  fi
  for tool in podman podman-compose; do
    command -v "$tool" >/dev/null || { echo "Error: '$tool' not found in PATH." >&2; exit 1; }
  done
  # On macOS podman runs in a VM that is off after a reboot.
  if [[ "$(uname)" == Darwin ]] && ! podman info >/dev/null 2>&1; then
    echo "Starting the podman machine..."
    podman machine start 2>&1 | _log_as podman \
      || _start_failed "the podman machine did not start (first time: podman machine init)." podman
  fi
}

case "$cmd" in

  # ── Whole stack in the background ───────────────────────────────────────────
  start)
    for name in api ui; do
      if _bg_pid "$name" >/dev/null; then
        echo "Already running ($name). Restart with: ./manage.sh stop && ./manage.sh start" >&2
        exit 1
      fi
    done
    mkdir -p "$LOG_DIR"
    # Owner-only: some podman-compose versions print the containers' passwords.
    touch "$DEV_LOG" && chmod 600 "$DEV_LOG"
    _start_preflight
    printf '\n=== start %s ===\n' "$(date '+%Y-%m-%d %H:%M:%S')" >> "$DEV_LOG"
    echo "Starting in the background. Log: $DEV_LOG"

    $COMPOSE up -d postgres keycloak 2>&1 | _log_as compose \
      || _start_failed "the containers did not start." compose
    for name in postgres keycloak; do
      _bg_stop "$name"
      _bg "$name" $COMPOSE logs -f "$name"
    done
    _wait_for postgres 90 "" _pg_ready

    printf '  %-10s ' migrate
    if ! bash "$REPO_ROOT/manage.sh" migrate 2>&1 | _log_as migrate; then
      echo "failed"; _start_failed "migrations failed." migrate
    fi
    echo "done"

    _bg api env PYTHONUNBUFFERED=1 bash "$REPO_ROOT/manage.sh" api
    _bg ui bash "$REPO_ROOT/manage.sh" ui
    _wait_for keycloak 180 "" _http_ok http://localhost:8081/realms/cigarlog/.well-known/openid-configuration
    _wait_for api 60 api _http_ok http://localhost:8000/healthz
    _wait_for ui 60 ui _http_ok http://localhost:5173/

    echo ""
    echo "  App      : http://localhost:5173"
    echo "  API      : http://localhost:8000/docs"
    echo "  Keycloak : http://localhost:8081"
    echo ""
    echo "Follow the log : tail -f logs/dev.log"
    echo "Stop everything: ./manage.sh stop"
    ;;

  stop)
    mkdir -p "$LOG_DIR"
    echo "Stopping UI, API and containers (database data is kept)..."
    _stop_all
    echo "Stopped."
    ;;

  # ── First-time setup ────────────────────────────────────────────────────────
  install)
    echo "=== API (pip) ==="
    cd "$API_DIR" && pip install -e ".[dev]"
    echo "=== DB (pip) ==="
    cd "$DB_DIR" && pip install -r requirements-dev.txt
    echo "=== UI (npm) ==="
    cd "$UI_DIR" && npm install
    echo ""
    echo "Done. Next: ./manage.sh up && ./manage.sh migrate"
    ;;

  # ── Local containers ────────────────────────────────────────────────────────
  up)
    echo "Starting postgres and Keycloak..."
    $COMPOSE up -d postgres keycloak
    echo ""
    echo "  Postgres  : localhost:5433  (db: cigarlog_db)"
    echo "  Keycloak  : http://localhost:8081  ($KEYCLOAK_ADMIN / see .env)"
    echo ""
    echo "Keycloak takes ~30s to be ready. Check: ./manage.sh logs keycloak"
    echo "Next: ./manage.sh migrate"
    ;;

  down)
    $COMPOSE down
    ;;

  logs)
    SERVICE="${1:-}"
    if [[ -n "$SERVICE" ]]; then
      $COMPOSE logs -f "$SERVICE"
    else
      $COMPOSE logs -f
    fi
    ;;

  ps)
    $COMPOSE ps
    ;;

  # ── OIDC provider switching ─────────────────────────────────────────────────
  oidc:mock)
    echo "Starting mock OIDC provider (port 8080)..."
    $COMPOSE up -d oidc
    echo ""
    echo "  Mock OIDC issuer : http://localhost:8080/local"
    echo ""
    echo "Run the API + UI pointed at mock OIDC:"
    echo "  OIDC_ISSUER=http://localhost:8080/local ./manage.sh api"
    echo "  VITE_OIDC_AUTHORITY=http://localhost:8080/local ./manage.sh ui"
    ;;

  oidc:keycloak)
    echo "Starting Keycloak (port 8081)..."
    $COMPOSE up -d keycloak
    echo ""
    echo "  Keycloak admin UI : http://localhost:8081  ($KEYCLOAK_ADMIN / see .env)"
    echo "  Realm issuer      : http://localhost:8081/realms/cigarlog"
    echo "  Test user         : admin@cigarlog.local / changeme-dev"
    echo ""
    echo "Run the API and UI pointed at Keycloak:"
    echo "  OIDC_ISSUER=http://localhost:8081/realms/cigarlog JWT_AUDIENCE=cigarlog ./manage.sh api"
    echo "  VITE_OIDC_AUTHORITY=http://localhost:8081/realms/cigarlog VITE_OIDC_CLIENT_ID=cigarlog ./manage.sh ui"
    ;;

  # ── Database ────────────────────────────────────────────────────────────────
  migrate)
    echo "Applying Alembic migrations..."
    cd "$DB_DIR"
    _use_venv "$DB_DIR"
    DATABASE_URL="$MIGRATE_DB_URL" alembic upgrade head
    echo "Done."
    ;;

  migrate:down)
    STEPS="${1:-1}"
    echo "Rolling back $STEPS migration(s)..."
    cd "$DB_DIR"
    _use_venv "$DB_DIR"
    DATABASE_URL="$MIGRATE_DB_URL" alembic downgrade "-$STEPS"
    ;;

  migrate:status)
    _use_venv "$DB_DIR"
    cd "$DB_DIR" && DATABASE_URL="$MIGRATE_DB_URL" alembic current
    ;;

  # ── Dev servers ─────────────────────────────────────────────────────────────
  api)
    # Defaults to Keycloak; override OIDC_ISSUER + JWT_AUDIENCE for other providers
    cd "$API_DIR"
    _use_venv "$API_DIR"
    APP_ENV=dev \
    DATABASE_URL="$APP_DB_URL" \
    OIDC_ISSUER="${OIDC_ISSUER:-http://localhost:8081/realms/cigarlog}" \
    JWT_AUDIENCE="${JWT_AUDIENCE:-cigarlog}" \
    DEBUG="${DEBUG:-true}" \
    uvicorn app.main:app --reload --port 8000
    ;;

  ui)
    # Defaults to Keycloak; .env.local overrides for Cognito
    cd "$UI_DIR"
    VITE_OIDC_AUTHORITY="${VITE_OIDC_AUTHORITY:-http://localhost:8081/realms/cigarlog}" \
    VITE_OIDC_CLIENT_ID="${VITE_OIDC_CLIENT_ID:-cigarlog}" \
    VITE_API_BASE_URL="${VITE_API_BASE_URL:-http://localhost:8000}" \
    npm run dev
    ;;

  # ── Tests ───────────────────────────────────────────────────────────────────
  test:db)
    _pytest "$DB_DIR" "${@}"
    ;;

  test:api)
    _pytest "$API_DIR" "${@}"
    ;;

  test:ui)
    cd "$UI_DIR" && npm test "${@}"
    ;;

  test:infra)
    bash "$INFRA_DIR/tests/validate_test.sh"
    ;;

  test)
    echo "=== infra ===" && bash "$INFRA_DIR/tests/validate_test.sh"
    echo "=== db ===" && _pytest "$DB_DIR" -x
    echo "=== api ===" && _pytest "$API_DIR" -x
    echo "=== ui ===" && (cd "$UI_DIR" && npm test)
    echo ""
    echo "All tests passed."
    ;;

  # ── Infrastructure (OpenTofu / real AWS) ────────────────────────────────────
  infra:init)
    _require_tofu
    cd "$INFRA_DIR" && tofu init
    ;;

  infra:plan)
    _require_tofu
    cd "$INFRA_DIR" && tofu plan "${@}"
    ;;

  infra:apply)
    _require_tofu
    cd "$INFRA_DIR"
    tofu apply "${@}"
    echo ""
    echo "Writing .env files from tofu outputs..."
    cd "$REPO_ROOT" && _env_file
    echo ""
    echo "Restart './manage.sh api' and './manage.sh ui' to pick up Cognito settings."
    ;;

  infra:migrate)
    # Postgres on AWS accepts connections only from inside the VPC, so migrations
    # run as a one-off ECS task from the image in the <app>-migrate ECR repository.
    _require_tofu
    cd "$INFRA_DIR"
    cluster="$(tofu output -raw ecs_cluster_name)"
    task_def="$(tofu output -raw migrate_task_definition)"
    network="$(tofu output -raw migrate_network_configuration)"
    task_arn="$(aws ecs run-task --cluster "$cluster" --task-definition "$task_def" \
      --launch-type FARGATE --network-configuration "$network" \
      --query 'tasks[0].taskArn' --output text)"
    if [[ -z "$task_arn" || "$task_arn" == "None" ]]; then
      echo "Error: ECS did not start the migrate task." >&2
      exit 1
    fi
    echo "Running $task_arn ..."
    aws ecs wait tasks-stopped --cluster "$cluster" --tasks "$task_arn"
    exit_code="$(aws ecs describe-tasks --cluster "$cluster" --tasks "$task_arn" \
      --query 'tasks[0].containers[0].exitCode' --output text)"
    if [[ "$exit_code" != "0" ]]; then
      reason="$(aws ecs describe-tasks --cluster "$cluster" --tasks "$task_arn" \
        --query 'tasks[0].stoppedReason' --output text)"
      echo "Error: migration failed (exit code: $exit_code): $reason" >&2
      echo "Migration output is in CloudWatch, log streams 'migrate/...'." >&2
      exit 1
    fi
    echo "Migrations applied."
    ;;

  infra:destroy)
    _require_tofu
    echo "WARNING: this will destroy all AWS resources for cigarlog."
    read -r -p "Type 'yes' to confirm: " confirm
    if [[ "$confirm" != "yes" ]]; then
      echo "Aborted."
      exit 0
    fi
    cd "$INFRA_DIR" && tofu destroy "${@}"
    ;;

  infra:outputs)
    _require_tofu
    cd "$INFRA_DIR" && tofu output
    ;;

  infra:env)
    # Write .env / .env.local from current tofu outputs without re-applying
    _env_file
    ;;

  # ── User management ─────────────────────────────────────────────────────────
  users)
    _require_psql
    _psql -c \
      "SELECT id, email, display_name, role, trusted, created_at FROM app_user ORDER BY created_at;"
    ;;

  promote)
    EMAIL="${1:-}"
    if [[ -z "$EMAIL" ]]; then
      echo "Usage: ./manage.sh promote <email>" >&2
      exit 1
    fi
    _require_psql
    echo "Promoting $EMAIL to admin..."
    _psql -c "UPDATE app_user SET role = 'admin', trusted = true WHERE email = lower('${EMAIL}');"
    _psql -c "SELECT id, email, display_name, role, trusted FROM app_user WHERE email = lower('${EMAIL}');"
    ;;

  demote)
    EMAIL="${1:-}"
    if [[ -z "$EMAIL" ]]; then
      echo "Usage: ./manage.sh demote <email>" >&2
      exit 1
    fi
    _require_psql
    _psql -c "UPDATE app_user SET role = 'member', trusted = false WHERE email = lower('${EMAIL}');"
    _psql -c "SELECT id, email, display_name, role, trusted FROM app_user WHERE email = lower('${EMAIL}');"
    ;;

  curator)
    EMAIL="${1:-}"
    if [[ -z "$EMAIL" ]]; then
      echo "Usage: ./manage.sh curator <email>" >&2
      exit 1
    fi
    _require_psql
    echo "Setting $EMAIL as curator..."
    _psql -c "UPDATE app_user SET role = 'curator', trusted = true WHERE email = lower('${EMAIL}');"
    _psql -c "SELECT id, email, display_name, role, trusted FROM app_user WHERE email = lower('${EMAIL}');"
    ;;

  # ── Help ────────────────────────────────────────────────────────────────────
  help|*)
    cat <<'EOF'
Usage: ./manage.sh <command> [args]

── First-time setup ──────────────────────────────────────────────────────────
  install               Install Python (pip) and Node (npm) dependencies

── Everything at once ────────────────────────────────────────────────────────
  start                 Start postgres, Keycloak, migrations, API and UI in the
                        background; all output is appended to logs/dev.log
  stop                  Stop all of it (database data is kept)

── Local dev (mock OIDC) ─────────────────────────────────────────────────────
  up                    Start postgres + mock OIDC containers
  down                  Stop all containers
  logs [service]        Tail container logs (postgres | oidc | keycloak)
  ps                    Show running containers

  oidc:mock             Start mock OIDC provider on :8080 (default)
  oidc:keycloak         Start Keycloak on :8081 (realm: cigarlog, test user inside)

  migrate               Apply Alembic migrations (run after 'up')
  migrate:down [n]      Roll back n migrations (default 1)
  migrate:status        Show current migration revision

  api                   Run FastAPI dev server on :8000 (hot reload)
  ui                    Run Vite dev server on :5173 (hot reload)

── Tests ─────────────────────────────────────────────────────────────────────
  test                  Run all test suites
  test:infra            tofu validate
  test:db               pytest src/db/tests/
  test:api              pytest src/api/tests/
  test:ui               vitest run

── Infrastructure (real AWS / OpenTofu) ──────────────────────────────────────
  infra:init            tofu init
  infra:plan [args]     tofu plan
  infra:apply [args]    tofu apply, then write .env files from outputs
  infra:migrate         Run the migrate image as a one-off ECS task
  infra:destroy [args]  tofu destroy (prompts for confirmation)
  infra:outputs         Show all tofu outputs
  infra:env             Write .env / .env.local from current tofu outputs
                        (use after apply to switch api + ui to Cognito)

── User management ───────────────────────────────────────────────────────────
  users                 List all registered users
  promote <email>       Set role = admin, trusted = true
  curator <email>       Set role = curator, trusted = true
  demote <email>        Set role = member, trusted = false

── Typical workflows ─────────────────────────────────────────────────────────
  Whole app, one command (Keycloak):
    1. ./manage.sh install      ← first time only
    2. ./manage.sh start
    3. Open http://localhost:5173, sign in as admin@cigarlog.local / changeme-dev
    4. tail -f logs/dev.log     ← optional
    5. ./manage.sh stop

  Local dev (mock OIDC):
    1. ./manage.sh install
    2. ./manage.sh up
    3. ./manage.sh migrate
    4. ./manage.sh api          ← terminal 2
    5. ./manage.sh ui           ← terminal 3
    6. Open http://localhost:5173
    7. ./manage.sh promote <your-email>

  Local dev (Keycloak OIDC):
    1. ./manage.sh install
    2. ./manage.sh up && ./manage.sh oidc:keycloak
    3. ./manage.sh migrate
    4. OIDC_ISSUER=http://localhost:8081/realms/cigarlog JWT_AUDIENCE=cigarlog ./manage.sh api
    5. VITE_OIDC_AUTHORITY=http://localhost:8081/realms/cigarlog VITE_OIDC_CLIENT_ID=cigarlog ./manage.sh ui
    6. Open http://localhost:5173
    7. Sign in as admin@cigarlog.local / changeme-dev
    8. ./manage.sh promote admin@cigarlog.local

  Switch to Cognito (needs AWS credentials):
    1. ./manage.sh infra:init
    2. ./manage.sh infra:apply -var="cognito_domain_prefix=cigarlog-yourname"
    3. Restart api + ui terminals (they pick up .env / .env.local automatically)
EOF
    ;;

esac
