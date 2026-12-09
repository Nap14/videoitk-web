#!/usr/bin/env bash
# Runs ON the alwaysdata server, once: moves the data from SQLite to the alwaysdata PostgreSQL.
#   ssh -t ACCOUNT@ssh-ACCOUNT.alwaysdata.net bash videoitk/app/deploy/alwaysdata/migrate-to-postgres.sh [--replace]
# --replace: the database already holds an older (test) copy; it is wiped and refilled in one transaction.
# Before: panel → Databases → PostgreSQL: user ACCOUNT_videoitk (full access) + database ACCOUNT_videoitk.
# The password is asked here (not stored in shell history). Order matters:
#   1. copy SQLite (snapshot) → Postgres;  2. only then write the database address into .env;
#   3. rename the SQLite file so nothing reads it by mistake. Then restart the site in the panel.
# The app keeps running on SQLite until that restart: do it when nobody uploads.
set -euo pipefail
ACCOUNT="$(whoami)"
APP="$HOME/videoitk/app"
DATA="$HOME/videoitk/data"
ENV_FILE="$APP/.env"
DB_NAME="${DB_NAME:-${ACCOUNT}_videoitk}"
DB_USER="${DB_USER:-${ACCOUNT}_videoitk}"
DB_HOST="postgresql-$ACCOUNT.alwaysdata.net"

[ -f "$DATA/videoitk.db" ] || { echo "Немає $DATA/videoitk.db: переносити нічого (або вже перенесено)." >&2; exit 1; }
if grep -qE '^DATABASE_URL=postgres' "$ENV_FILE"; then
  echo "У .env уже вказано PostgreSQL. Повторно не переношу." >&2; exit 1
fi

read -r -s -p "Пароль користувача $DB_USER (з панелі alwaysdata): " DB_PASS; echo
[ -n "$DB_PASS" ] || { echo "Порожній пароль" >&2; exit 1; }

URL="$(DB_PASS="$DB_PASS" "$APP/backend/.venv/bin/python" - "$DB_USER" "$DB_HOST" "$DB_NAME" <<'PY'
import os, sys, urllib.parse as u
user, host, db = sys.argv[1:4]
q = lambda v: u.quote(v, safe="")
print(f"postgresql+psycopg2://{q(user)}:{q(os.environ['DB_PASS'])}@{host}:5432/{q(db)}?sslmode=require")
PY
)"

# The database may already hold a test copy (e.g. filled from a Mac to try it): refresh it on request
REPLACE=()
if [ "${1:-}" = "--replace" ]; then
  read -r -p "Стерти вміст $DB_NAME і залити свіжі дані з SQLite? Введіть yes: " ANSWER
  [ "$ANSWER" = "yes" ] || { echo "Скасовано" >&2; exit 1; }
  REPLACE=(--replace)
fi

echo "==> 1/3 Копіюю дані SQLite → PostgreSQL ($DB_NAME)"
(cd "$APP/backend" && DATABASE_URL="$URL" .venv/bin/python -m app.cli copy-from-sqlite --source "$DATA/videoitk.db" "${REPLACE[@]}")

echo "==> 2/3 Записую адресу бази в .env"
cp -p "$ENV_FILE" "$ENV_FILE.before-postgres"
URL="$URL" "$APP/backend/.venv/bin/python" - "$ENV_FILE" <<'PY'
import os, sys
path = sys.argv[1]
lines = open(path, encoding="utf-8").read().splitlines()
new = f"DATABASE_URL={os.environ['URL']}"
lines = [new if l.startswith("DATABASE_URL=") else l for l in lines]
if new not in lines:
    lines.append(new)
open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
PY
chmod 600 "$ENV_FILE"

echo "==> 3/3 Відкладаю SQLite-файл (лишається як запасна копія)"
STAMP="$(date +%Y%m%d%H%M%S)"
for f in videoitk.db videoitk.db-wal videoitk.db-shm; do
  [ -f "$DATA/$f" ] && mv "$DATA/$f" "$DATA/$f.migrated-$STAMP"
done

echo
echo "✅ Готово. Тепер: панель alwaysdata → Web → Sites → Restart."
echo "   Відкат: mv $DATA/videoitk.db.migrated-$STAMP $DATA/videoitk.db; cp $ENV_FILE.before-postgres $ENV_FILE; Restart."
