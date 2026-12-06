#!/usr/bin/env bash
# Backup of everything VideoITK needs to be restored: SQLite DB (consistent online snapshot)
# or a PostgreSQL dump (when DATABASE_URL points to Postgres),
# thumbnails, encrypted secrets + keys (data/secrets) and the .env file.
# Runs daily from cron (GCP: setup-server.sh; alwaysdata: Scheduled task). By hand: deploy/gcp/backup.sh
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
DATA="${VIDEOITK_DATA:-/opt/videoitk/data}"
OUT_DIR="${VIDEOITK_BACKUP_DIR:-/opt/videoitk/backups}"
BACKUP_BUCKET=""
BACKUP_KEEP_DAYS=14
if [ -f "$REPO_DIR/.env" ]; then
  BACKUP_BUCKET="$(grep -E '^BACKUP_BUCKET=' "$REPO_DIR/.env" | cut -d= -f2- || true)"
  # DATA_PATH (docker host folder) or DATA_DIR (app running directly, e.g. alwaysdata)
  d="$(grep -E '^(DATA_PATH|DATA_DIR)=' "$REPO_DIR/.env" | head -1 | cut -d= -f2- || true)"; DATA="${VIDEOITK_DATA:-${d:-$DATA}}"
  o="$(grep -E '^BACKUP_DIR=' "$REPO_DIR/.env" | cut -d= -f2- || true)"; OUT_DIR="${VIDEOITK_BACKUP_DIR:-${o:-$OUT_DIR}}"
  k="$(grep -E '^BACKUP_KEEP_DAYS=' "$REPO_DIR/.env" | cut -d= -f2- || true)"; BACKUP_KEEP_DAYS="${k:-14}"
fi

STAMP="$(date -u +%Y%m%d-%H%M%S)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/data" "$OUT_DIR"

# 1. Consistent DB snapshot while the app keeps running (SQLite online backup API)
if [ -f "$DATA/videoitk.db" ]; then
  python3 - "$DATA/videoitk.db" "$WORK/data/videoitk.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1], timeout=30)
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
dst.close(); src.close()
PY
fi

# 1b. PostgreSQL (if DATABASE_URL in .env points to it): plain SQL dump
DB_URL=""
[ -f "$REPO_DIR/.env" ] && DB_URL="$(grep -E '^DATABASE_URL=' "$REPO_DIR/.env" | cut -d= -f2- || true)"
if [[ "$DB_URL" == postgresql* ]]; then
  # pg_dump wants postgresql://... (without the SQLAlchemy "+psycopg2" driver suffix)
  pg_dump --no-owner --no-privileges "$(echo "$DB_URL" | sed -E 's#^postgresql\+[a-z0-9]+://#postgresql://#')" \
    | gzip > "$WORK/postgres.sql.gz"
fi

# 2. Everything else from the data folder (without the live DB files)
tar -C "$DATA" --exclude='./videoitk.db' --exclude='./videoitk.db-wal' --exclude='./videoitk.db-shm' \
    -cf - . | tar -C "$WORK/data" -xf -
[ -f "$REPO_DIR/.env" ] && cp "$REPO_DIR/.env" "$WORK/env"

ARCHIVE="$OUT_DIR/videoitk-$STAMP.tar.gz"
tar -C "$WORK" -czf "$ARCHIVE" .
chmod 600 "$ARCHIVE"
echo "$(date -u +%FT%TZ) local backup: $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1))"

# 3. Rotate local copies
find "$OUT_DIR" -name 'videoitk-*.tar.gz' -mtime +"$BACKUP_KEEP_DAYS" -delete

# 4. Off-server copy (Cloud Storage). Old objects there are deleted by the bucket lifecycle rule.
if [ -n "$BACKUP_BUCKET" ]; then
  if gcloud storage cp "$ARCHIVE" "${BACKUP_BUCKET%/}/" --quiet; then
    echo "$(date -u +%FT%TZ) uploaded to $BACKUP_BUCKET"
  else
    echo "$(date -u +%FT%TZ) ERROR: upload to $BACKUP_BUCKET failed (VM access scope for Storage?)" >&2
    exit 1
  fi
fi
