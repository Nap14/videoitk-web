#!/usr/bin/env bash
# Deploy / update VideoITK on alwaysdata. Run ON YOUR MAC from the repo:
#   bash deploy/alwaysdata/deploy.sh <account>
# <account> = your alwaysdata account name (the site will be https://<account>.alwaysdata.net).
# What it does: builds the frontend locally (the server has only 256 MB RAM), updates the code on
# the server from GitHub, installs Python deps, uploads frontend/dist and restarts the app.
set -euo pipefail
ACCOUNT="${1:?Вкажіть акаунт alwaysdata: bash deploy/alwaysdata/deploy.sh <account>}"
SSH_HOST="$ACCOUNT@ssh-$ACCOUNT.alwaysdata.net"
REPO_URL="$(git config --get remote.origin.url)"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
cd "$(git rev-parse --show-toplevel)"

# The server takes code from GitHub, so local commits must be pushed first
git fetch -q origin "$BRANCH"
if [ "$(git rev-parse HEAD)" != "$(git rev-parse "origin/$BRANCH")" ]; then
  echo "⚠️  Локальна гілка $BRANCH не збігається з origin/$BRANCH. Спершу: git push" >&2
  exit 1
fi
if [ -n "$(git status --porcelain -- frontend backend)" ]; then
  echo "⚠️  Є незакомічені зміни у frontend/ або backend/: на сервер піде версія з GitHub." >&2
fi

echo "==> 1/4 Збираю фронтенд локально"
(cd frontend && npm ci --silent && npm run build --silent)

# One SSH connection for all steps (one password prompt, if you don't use an SSH key)
CTL="$(mktemp -u /tmp/videoitk-ssh.XXXXXX)"
SSH=(ssh -o ControlMaster=auto -o ControlPath="$CTL" -o ControlPersist=120)
trap '"${SSH[@]}" -O exit "$SSH_HOST" 2>/dev/null || true' EXIT

echo "==> 2/4 Оновлюю код на сервері"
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
bash "$APP/deploy/alwaysdata/server-setup.sh"
REMOTE

echo "==> 3/4 Завантажую фронтенд"
rsync -az --delete -e "ssh -o ControlPath=$CTL" frontend/dist/ "$SSH_HOST:videoitk/app/frontend/dist/"

echo "==> 4/4 Перезапуск"
"${SSH[@]}" "$SSH_HOST" bash videoitk/app/deploy/alwaysdata/restart.sh
echo
echo "✅ Готово: https://$ACCOUNT.alwaysdata.net"
