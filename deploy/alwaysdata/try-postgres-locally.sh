#!/usr/bin/env bash
# Runs ON YOUR MAC. Tries the alwaysdata PostgreSQL before production uses it:
#   bash deploy/alwaysdata/try-postgres-locally.sh copy [--replace]   # latest prod backup → Postgres
#   bash deploy/alwaysdata/try-postgres-locally.sh serve              # local server on that Postgres
# The database address (with the password) is read from ~/.videoitk-pg.env (one line, chmod 600):
#   DATABASE_URL=postgresql+psycopg2://ACCOUNT_videoitk:PASSWORD@postgresql-ACCOUNT.alwaysdata.net:5432/ACCOUNT_videoitk?sslmode=require
# The prod backup (keys, thumbnails, YouTube tokens) is unpacked to ~/videoitk-pgtest/data, so the
# copied data can be decrypted. That makes the local server act with REAL accounts: only browse,
# do not upload videos or sync LMS from it.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
CMD="${1:?copy | serve}"; shift || true
ENV_FILE="${VIDEOITK_PG_ENV:-$HOME/.videoitk-pg.env}"
WORK="$HOME/videoitk-pgtest"
DATA="$WORK/data"
PORT="${PORT:-8090}"

[ -f "$ENV_FILE" ] || { echo "Немає $ENV_FILE (рядок DATABASE_URL=..., див. початок скрипта)" >&2; exit 1; }
chmod 600 "$ENV_FILE"
DATABASE_URL="$(grep -E '^DATABASE_URL=postgres' "$ENV_FILE" | head -1 | cut -d= -f2-)"
[ -n "$DATABASE_URL" ] || { echo "У $ENV_FILE немає рядка DATABASE_URL=postgresql+psycopg2://..." >&2; exit 1; }
export DATABASE_URL DATA_DIR="$DATA"

case "$CMD" in
  copy)
    ARCHIVE="${ARCHIVE:-$(ls -t "$HOME"/videoitk-backups/videoitk-*.tar.gz | head -1)}"
    echo "==> Бекапу prod: $ARCHIVE"
    rm -rf "$WORK"; mkdir -p "$WORK"; chmod 700 "$WORK"
    tar -C "$WORK" -xzf "$ARCHIVE" ./data
    rm -f "$DATA/env"
    echo "==> Копіюю в PostgreSQL (адреса з $ENV_FILE)"
    (cd backend && .venv/bin/python -m app.cli copy-from-sqlite --source "$DATA/videoitk.db" "$@")
    ;;
  serve)
    [ -d "$DATA/secrets" ] || { echo "Спершу: bash $0 copy" >&2; exit 1; }
    [ -f frontend/dist/index.html ] || (cd frontend && npm run build --silent)
    echo "==> http://127.0.0.1:$PORT  (дані prod з PostgreSQL; лише перегляд!)  Зупинити: Ctrl+C"
    cd backend
    FRONTEND_DIST="$PWD/../frontend/dist" PUBLIC_BASE_URL="http://127.0.0.1:$PORT" \
      CORS_ORIGINS="http://127.0.0.1:$PORT" \
      exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
    ;;
  *) echo "Команди: copy [--replace] | serve" >&2; exit 1 ;;
esac
