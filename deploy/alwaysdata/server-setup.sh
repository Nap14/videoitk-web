#!/usr/bin/env bash
# Runs ON the alwaysdata server (called by deploy.sh over SSH, or by hand).
# Creates/updates the Python venv, data folders and (first time) the .env file.
set -euo pipefail
APP="$HOME/videoitk/app"
cd "$APP"

mkdir -p "$HOME/videoitk/data" "$HOME/videoitk/backups"
chmod 700 "$HOME/videoitk/data" "$HOME/videoitk/backups"

# Python 3.12+ (alwaysdata ships many versions; take the newest suitable one)
PY=""
for v in python3.13 python3.12 python3; do
  if command -v "$v" >/dev/null 2>&1 && "$v" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
    PY="$v"; break
  fi
done
[ -n "$PY" ] || { echo "Потрібен Python 3.12+. У панелі: Environment → Python → версія 3.12" >&2; exit 1; }

if [ ! -x backend/.venv/bin/uvicorn ]; then
  echo "==> Створюю venv ($($PY --version))"
  "$PY" -m venv backend/.venv
fi
echo "==> Встановлюю залежності"
backend/.venv/bin/pip install -q --upgrade pip
backend/.venv/bin/pip install -q -r backend/requirements.txt

if [ ! -f .env ]; then
  ACCOUNT="$(whoami)"
  DOMAIN="${VIDEOITK_DOMAIN:-$ACCOUNT.alwaysdata.net}"
  umask 077
  cat > .env <<ENV
# VideoITK on alwaysdata. Не комітити!
DATA_DIR=$HOME/videoitk/data
BACKUP_DIR=$HOME/videoitk/backups
BACKUP_KEEP_DAYS=7
# Диск на сторінці «Статистика»: ліміт тарифу (безкоштовний = 1 ГБ) і папка, яку він рахує
STORAGE_LIMIT_MB=1024
STORAGE_ROOT=$HOME
FRONTEND_DIST=$APP/frontend/dist
PUBLIC_BASE_URL=https://$DOMAIN
CORS_ORIGINS=https://$DOMAIN

# База: порожньо = SQLite у DATA_DIR. Для PostgreSQL alwaysdata (див. README, крок 6):
# DATABASE_URL=postgresql+psycopg2://ACCOUNT_videoitk:ПАРОЛЬ@postgresql-ACCOUNT.alwaysdata.net:5432/ACCOUNT_videoitk
DATABASE_URL=

# Ключі: порожньо = згенеруються один раз у data/secrets (потрапляють у бекап).
JWT_SECRET=
SECRET_ENCRYPTION_KEY=

# Google OAuth Client типу «Web application» (з проєкту школи)
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=

DEFAULT_TIMEZONE=Europe/Kyiv
SCHOOL_TIMEZONE=Europe/Kyiv
DEFAULT_SCHOOL_ID=
ENV
  chmod 600 .env
  echo "==> Створено $APP/.env (домен: $DOMAIN). Впишіть GOOGLE_CLIENT_ID/SECRET: nano $APP/.env"
fi
echo "==> Готово"
