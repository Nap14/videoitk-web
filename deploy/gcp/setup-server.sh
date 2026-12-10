#!/usr/bin/env bash
# One-time setup of a fresh Google Cloud VM (Debian 12 / Ubuntu) for VideoITK.
# Run from the cloned repo:   sudo bash deploy/gcp/setup-server.sh
# Safe to run again.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Запустіть через sudo: sudo bash deploy/gcp/setup-server.sh" >&2
  exit 1
fi

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
BASE=/opt/videoitk
APP_USER="${SUDO_USER:-$(logname 2>/dev/null || echo root)}"

echo "==> 1/6 Swap 2 GB (e2-micro has only 1 GB RAM; needed for docker builds)"
if ! swapon --show | grep /swapfile >/dev/null; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
sysctl -q vm.swappiness=20
echo 'vm.swappiness=20' > /etc/sysctl.d/99-videoitk.conf

echo "==> 2/6 System packages + automatic security updates"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q ca-certificates curl git python3 unattended-upgrades
dpkg-reconfigure -f noninteractive unattended-upgrades || true

echo "==> 3/6 Docker"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
mkdir -p /etc/docker
if [ ! -f /etc/docker/daemon.json ]; then
  cat > /etc/docker/daemon.json <<'JSON'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" }
}
JSON
  systemctl restart docker
fi
systemctl enable --now docker
if [ "$APP_USER" != "root" ]; then
  usermod -aG docker "$APP_USER"
fi

echo "==> 4/6 Data folders"
mkdir -p "$BASE/data" "$BASE/backups"
# uid 10001 = the unprivileged user inside the backend container
chown -R 10001:10001 "$BASE/data"
chmod 700 "$BASE/data" "$BASE/backups"

echo "==> 5/6 Daily backup at 03:30 server time (UTC)"
chmod +x "$REPO_DIR/deploy/gcp/"*.sh
cat > /etc/cron.d/videoitk-backup <<CRON
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
30 3 * * * root $REPO_DIR/deploy/gcp/backup.sh >> /var/log/videoitk-backup.log 2>&1
CRON
chmod 644 /etc/cron.d/videoitk-backup

echo "==> 6/6 Done"
echo
echo "Далі:"
echo "  1) вийдіть і зайдіть по SSH знову (щоб docker працював без sudo)"
echo "  2) cd $REPO_DIR && bash deploy/gcp/make-env.sh"
echo "  3) docker compose -f docker-compose.gcp.yml up -d --build"
