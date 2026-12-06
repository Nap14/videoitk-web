#!/usr/bin/env bash
# Restore a backup made by backup.sh (or a migrated local data archive).
#   sudo bash deploy/gcp/restore.sh /opt/videoitk/backups/videoitk-YYYYmmdd-HHMMSS.tar.gz
# The current data folder is moved aside (not deleted) first.
set -euo pipefail
ARCHIVE="${1:?Вкажіть шлях до архіву .tar.gz}"
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
DATA="${VIDEOITK_DATA:-/opt/videoitk/data}"
COMPOSE=(docker compose -f "$REPO_DIR/docker-compose.gcp.yml" --project-directory "$REPO_DIR")

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
tar -C "$WORK" -xzf "$ARCHIVE"
# backup.sh layout: ./data + ./env ; a plain data archive: files at the top level
SRC="$WORK/data"; [ -d "$SRC" ] || SRC="$WORK"
[ -f "$SRC/videoitk.db" ] || { echo "У архіві немає videoitk.db" >&2; exit 1; }

"${COMPOSE[@]}" stop backend || true
if [ -d "$DATA" ]; then
  mv "$DATA" "$DATA.before-restore.$(date +%Y%m%d%H%M%S)"
fi
mkdir -p "$DATA"
cp -a "$SRC/." "$DATA/"
rm -f "$DATA/env"
chown -R 10001:10001 "$DATA"
chmod 700 "$DATA"
if [ -f "$WORK/env" ] && [ ! -f "$REPO_DIR/.env" ]; then
  cp "$WORK/env" "$REPO_DIR/.env" && chmod 600 "$REPO_DIR/.env"
  echo "Відновлено також .env"
fi
"${COMPOSE[@]}" up -d
echo "✅ Відновлено з $ARCHIVE"
