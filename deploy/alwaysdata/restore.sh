#!/usr/bin/env bash
# Runs ON the alwaysdata server. Restores a data archive (backup.sh archive or a migrated
# local backend/data archive). The current data folder is moved aside, not deleted.
#   bash ~/videoitk/app/deploy/alwaysdata/restore.sh ~/videoitk-data.tar.gz
set -euo pipefail
ARCHIVE="${1:?Вкажіть шлях до архіву .tar.gz}"
DATA="$HOME/videoitk/data"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
tar -C "$WORK" -xzf "$ARCHIVE"
SRC="$WORK/data"; [ -d "$SRC" ] || SRC="$WORK"
PG_DUMP_FILE="$WORK/postgres.sql.gz"
[ -f "$SRC/videoitk.db" ] || [ -f "$PG_DUMP_FILE" ] || { echo "У архіві немає бази (videoitk.db або postgres.sql.gz)" >&2; exit 1; }

bash "$HOME/videoitk/app/deploy/alwaysdata/restart.sh" || true
[ -d "$DATA" ] && mv "$DATA" "$DATA.before-restore.$(date +%Y%m%d%H%M%S)"
mkdir -p "$DATA"
cp -a "$SRC/." "$DATA/"
rm -f "$DATA/env"
chmod 700 "$DATA"
if [ -f "$PG_DUMP_FILE" ]; then
  # The database itself is not overwritten automatically (it would wipe the live data):
  KEEP="$HOME/videoitk/backups/restore-postgres-$(date +%Y%m%d%H%M%S).sql.gz"
  cp "$PG_DUMP_FILE" "$KEEP"; chmod 600 "$KEEP"
  echo "⚠️  Файли відновлено. База PostgreSQL — окремо, у ПОРОЖНЮ базу (панель: видалити й створити її знову), потім:"
  echo "    gunzip -c $KEEP | psql \"\$(grep '^DATABASE_URL=' ~/videoitk/app/.env | cut -d= -f2- | sed -E 's#^postgresql\+[a-z0-9]+://#postgresql://#')\""
  echo "    і Restart сайту в панелі."
else
  echo "✅ Дані відновлено з $ARCHIVE. Відкрийте сайт: застосунок запуститься з новими даними."
fi
