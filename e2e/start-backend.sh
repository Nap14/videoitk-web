#!/usr/bin/env bash
# Started by Playwright (playwright.config.ts → webServer). A separate backend for e2e tests:
# its own empty SQLite in e2e/.data (wiped on every run), the built frontend, one seeded superadmin.
# No Google/YouTube/LMS credentials: the real .env values are blanked, so tests can't reach them.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$HERE/../backend"
DATA="$HERE/.data"
PORT="${E2E_PORT:-8799}"
rm -rf "$DATA"; mkdir -p "$DATA"

export DATA_DIR="$DATA" DATABASE_URL="sqlite:///$DATA/e2e.db" FRONTEND_DIST="$HERE/../frontend/dist"
export PUBLIC_BASE_URL="http://127.0.0.1:$PORT" CORS_ORIGINS="http://127.0.0.1:$PORT"
export GOOGLE_CLIENT_ID='' GOOGLE_CLIENT_SECRET='' DEFAULT_SCHOOL_ID='' JWT_SECRET='' SECRET_ENCRYPTION_KEY=''

# The seeded superadmin: credentials from e2e/.env (git-ignored), see .env.example
if [ -f "$HERE/.env" ]; then set -a; . "$HERE/.env"; set +a; fi
: "${E2E_SUPERADMIN_EMAIL:?Немає E2E_SUPERADMIN_EMAIL у e2e/.env (див. .env.example)}"
: "${E2E_SUPERADMIN_PASSWORD:?Немає E2E_SUPERADMIN_PASSWORD у e2e/.env (див. .env.example)}"
cd "$BACKEND"
.venv/bin/python -m app.cli create-user --email "$E2E_SUPERADMIN_EMAIL" --name "${E2E_SUPERADMIN_NAME:-E2E Суперадмін}" \
  --role superadmin --password "$E2E_SUPERADMIN_PASSWORD" >/dev/null

exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning
