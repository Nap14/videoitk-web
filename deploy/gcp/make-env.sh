#!/usr/bin/env bash
# Creates the production .env for docker-compose.gcp.yml (asks a few questions).
#   bash deploy/gcp/make-env.sh
set -euo pipefail
cd "$(dirname "$0")/../.."

if [ -f .env ]; then
  read -r -p ".env вже існує. Перезаписати? [y/N] " ans
  [[ "$ans" =~ ^[Yy]$ ]] || { echo "Скасовано."; exit 0; }
  cp .env ".env.bak.$(date +%Y%m%d%H%M%S)"
fi

read -r -p "Домен сайту (напр. videoitk.duckdns.org): " DOMAIN
DOMAIN="${DOMAIN#https://}"; DOMAIN="${DOMAIN#http://}"; DOMAIN="${DOMAIN%/}"
[ -n "$DOMAIN" ] || { echo "Домен обов'язковий" >&2; exit 1; }

echo
echo "Google OAuth Client (тип «Web application»). Можна залишити порожнім і"
echo "дописати GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET у .env пізніше (через сайт їх не задати)."
read -r -p "GOOGLE_CLIENT_ID: " GOOGLE_CLIENT_ID
GOOGLE_CLIENT_SECRET=""
if [ -n "$GOOGLE_CLIENT_ID" ]; then
  read -r -s -p "GOOGLE_CLIENT_SECRET (не показується): " GOOGLE_CLIENT_SECRET; echo
fi

echo
read -r -p "Bucket для бекапів (напр. gs://videoitk-backups-xyz, Enter = лише локально): " BACKUP_BUCKET

umask 077
cat > .env <<ENV
# VideoITK production (docker-compose.gcp.yml). Не комітити!
DOMAIN=$DOMAIN
DATA_PATH=/opt/videoitk/data

# Ключі сесій і шифрування: порожньо = згенеруються один раз у /opt/videoitk/data/secrets
# (потрапляють у бекап). Обов'язково збережіть копію .encryption_key у менеджері паролів.
JWT_SECRET=
SECRET_ENCRYPTION_KEY=

GOOGLE_CLIENT_ID=$GOOGLE_CLIENT_ID
GOOGLE_CLIENT_SECRET=$GOOGLE_CLIENT_SECRET

DEFAULT_TIMEZONE=Europe/Kyiv
SCHOOL_TIMEZONE=Europe/Kyiv
DEFAULT_SCHOOL_ID=

BACKUP_BUCKET=$BACKUP_BUCKET
BACKUP_KEEP_DAYS=14
ENV
chmod 600 .env
echo
echo "✅ .env створено. Далі: docker compose -f docker-compose.gcp.yml up -d --build"
