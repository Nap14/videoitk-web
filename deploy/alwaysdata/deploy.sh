#!/usr/bin/env bash
# Deploy / update VideoITK on alwaysdata. Run ON YOUR MAC from the repo:
#   bash deploy/alwaysdata/deploy.sh <account>
# <account> = your alwaysdata account name (the site will be https://<account>.alwaysdata.net).
# What it does: builds the frontend locally (the server has only 256 MB RAM), updates the code on
# the server from GitHub, installs Python deps, uploads frontend/dist and restarts the app.
# Before touching the server it downloads a full data backup to ~/videoitk-backups (deploy stops if that fails).
set -euo pipefail
ACCOUNT="${1:?Вкажіть акаунт alwaysdata: bash deploy/alwaysdata/deploy.sh <account>}"
SSH_HOST="$ACCOUNT@ssh-$ACCOUNT.alwaysdata.net"
REPO_URL="$(git config --get remote.origin.url)"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
cd "$(git rev-parse --show-toplevel)"

# Only main goes to production: feature branches are merged first
if [ "$BRANCH" != "main" ]; then
  echo "⚠️  Деплой лише з гілки main (зараз: $BRANCH). Злийте зміни в main і запустіть знову." >&2
  exit 1
fi

# The server takes code from GitHub, so local commits must be pushed first
git fetch -q origin "$BRANCH"
if [ "$(git rev-parse HEAD)" != "$(git rev-parse "origin/$BRANCH")" ]; then
  echo "⚠️  Локальна гілка $BRANCH не збігається з origin/$BRANCH. Спершу: git push" >&2
  exit 1
fi
if [ -n "$(git status --porcelain -- frontend backend)" ]; then
  # the frontend is built from this working tree, so it would not match the code from GitHub
  echo "⚠️  Є незакомічені зміни у frontend/ або backend/. Закомітьте або сховайте їх (git stash) і запустіть знову." >&2
  exit 1
fi

echo "==> 1/5 Збираю фронтенд локально"
(cd frontend && npm ci --silent && npm run build --silent)

# One SSH connection for all steps (one password prompt, if you don't use an SSH key)
CTL="$(mktemp -u /tmp/videoitk-ssh.XXXXXX)"
SSH=(ssh -o ControlMaster=auto -o ControlPath="$CTL" -o ControlPersist=120)
trap '"${SSH[@]}" -O exit "$SSH_HOST" 2>/dev/null || true' EXIT

echo "==> 2/5 Бекап даних сервера на цей Mac (БД, обкладинки, секрети, .env)"
# Rule: never update the server without a fresh local copy of its data. Any failure here stops the deploy.
LOCAL_BACKUPS="${VIDEOITK_LOCAL_BACKUPS:-$HOME/videoitk-backups}"
mkdir -p "$LOCAL_BACKUPS" && chmod 700 "$LOCAL_BACKUPS"
REMOTE_ARCHIVE="$("${SSH[@]}" "$SSH_HOST" bash -s <<'REMOTE'
set -euo pipefail
OUT="$HOME/videoitk/backups/pre-deploy"
mkdir -p "$OUT"
VIDEOITK_DATA="$HOME/videoitk/data" VIDEOITK_BACKUP_DIR="$OUT" \
  bash "$HOME/videoitk/app/deploy/gcp/backup.sh" >&2
ls -t "$OUT"/videoitk-*.tar.gz | head -1
REMOTE
)"
[ -n "$REMOTE_ARCHIVE" ] || { echo "⚠️  Бекап не створено, деплой зупинено" >&2; exit 1; }
rsync -a -e "ssh -o ControlPath=$CTL" "$SSH_HOST:$REMOTE_ARCHIVE" "$LOCAL_BACKUPS/"
LOCAL_ARCHIVE="$LOCAL_BACKUPS/$(basename "$REMOTE_ARCHIVE")"
# The archive must hold the database: a PostgreSQL dump with the users table, or the SQLite file
if tar -tzf "$LOCAL_ARCHIVE" | grep 'postgres.sql.gz$' >/dev/null; then
  tar -xOzf "$LOCAL_ARCHIVE" ./postgres.sql.gz | gunzip | grep '^CREATE TABLE public.users ' >/dev/null \
    || { echo "⚠️  Дамп PostgreSQL у бекапі неповний, деплой зупинено" >&2; exit 1; }
else
  tar -tzf "$LOCAL_ARCHIVE" | grep 'data/videoitk.db$' >/dev/null \
    || { echo "⚠️  У бекапі немає бази (videoitk.db або дампа PostgreSQL), деплой зупинено" >&2; exit 1; }
fi
chmod 600 "$LOCAL_ARCHIVE"
echo "    Збережено: $LOCAL_ARCHIVE"
echo "    Відновити: scp його на сервер і bash ~/videoitk/app/deploy/alwaysdata/restore.sh <архів>"

echo "==> 3/5 Оновлюю код на сервері"
"${SSH[@]}" "$SSH_HOST" bash -s -- "$REPO_URL" "$BRANCH" <<'REMOTE'
set -euo pipefail
REPO_URL="$1"; BRANCH="$2"; APP="$HOME/videoitk/app"
mkdir -p "$HOME/videoitk"
if [ ! -d "$APP/.git" ]; then
  git clone -q --branch "$BRANCH" "$REPO_URL" "$APP"
else
  git -C "$APP" fetch -q origin "$BRANCH"
  git -C "$APP" reset -q --hard "origin/$BRANCH"
fi
# Local-only parts of the repo are not checked out on the server (e2e tests run on the Mac)
git -C "$APP" sparse-checkout set --no-cone '/*' '!/e2e/'
bash "$APP/deploy/alwaysdata/server-setup.sh"
REMOTE

echo "==> 4/5 Завантажую фронтенд"
rsync -az --delete -e "ssh -o ControlPath=$CTL" frontend/dist/ "$SSH_HOST:videoitk/app/frontend/dist/"

echo "==> 5/5 Перезапуск"
"${SSH[@]}" "$SSH_HOST" bash videoitk/app/deploy/alwaysdata/restart.sh
echo
echo "✅ Готово: https://$ACCOUNT.alwaysdata.net"
