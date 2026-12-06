#!/usr/bin/env bash
# Deploy the latest code from git:   bash deploy/gcp/update.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
git pull --ff-only
docker compose -f docker-compose.gcp.yml up -d --build
docker image prune -f >/dev/null
docker compose -f docker-compose.gcp.yml ps
