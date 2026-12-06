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
[ -f "$SRC/videoitk.db" ] || { echo "У архіві немає videoitk.db" >&2; exit 1; }

bash "$HOME/videoitk/app/deploy/alwaysdata/restart.sh" || true
[ -d "$DATA" ] && mv "$DATA" "$DATA.before-restore.$(date +%Y%m%d%H%M%S)"
mkdir -p "$DATA"
cp -a "$SRC/." "$DATA/"
rm -f "$DATA/env"
chmod 700 "$DATA"
echo "✅ Дані відновлено з $ARCHIVE. Відкрийте сайт: застосунок запуститься з новими даними."
