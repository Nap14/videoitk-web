#!/usr/bin/env bash
# Local quality gate: linters, type checks, tests. Used by the feature-review skill and by hand.
#   scripts/check.sh                 everything except the e2e run
#   scripts/check.sh backend e2e     only these parts
#   E2E=1 scripts/check.sh           everything including the Playwright run
# Parts: backend, frontend, e2e (lint + types; the run itself only with E2E=1 or `e2e-run`), devops.
# Exit code is non-zero if any step failed; every step runs anyway, so one report shows all problems.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PARTS=("$@")
[ ${#PARTS[@]} -eq 0 ] && PARTS=(backend frontend e2e devops)
[ "${E2E:-0}" = "1" ] && PARTS+=(e2e-run)

FAILED=()
step() { # step <name> <command...>
  local name="$1"; shift
  echo "::: $name"
  if "$@"; then echo "::: $name OK"; else echo "::: $name FAILED"; FAILED+=("$name"); fi
}
have() { command -v "$1" >/dev/null 2>&1; }
# A step that cannot run: a warning locally, a failure in CI (GitHub sets CI=true), so a missing tool
# never turns into a green build
skipped() {
  echo "::: $1 SKIPPED ($2)"
  if [ "${CI:-}" = "true" ]; then FAILED+=("$1 (skipped in CI: $2)"); fi
}

backend() {
  cd "$ROOT/backend" || return 1
  local py=.venv/bin/python
  [ -x "$py" ] || py=python3
  step "backend: ruff" "$py" -m ruff check .
  step "backend: pytest" "$py" -m pytest -q
  # models and migrations must agree, and there must be one head
  local tmp; tmp="$(mktemp -d)"
  step "backend: alembic single head" bash -c "[ \$($py -m alembic heads | wc -l) -eq 1 ]"
  step "backend: alembic check" env DATA_DIR="$tmp" DATABASE_URL="sqlite:///$tmp/check.db" \
    bash -c "$py -m alembic upgrade head >/dev/null && $py -m alembic check"
  rm -rf "$tmp"
}

frontend() {
  cd "$ROOT/frontend" || return 1
  step "frontend: eslint" npm run --silent lint
  step "frontend: tsc + build" npm run --silent build
}

e2e() {
  cd "$ROOT/e2e" || return 1
  step "e2e: eslint" npm run --silent lint
  step "e2e: tsc" npm run --silent typecheck
}

e2e-run() {
  cd "$ROOT/e2e" || return 1
  step "e2e: playwright" npm test
}

devops() {
  cd "$ROOT" || return 1
  step "devops: merge hook tests" python3 -m unittest discover -s .claude/hooks -q
  if have shellcheck; then
    step "devops: shellcheck" shellcheck -S warning deploy/*/*.sh e2e/start-backend.sh start_local.sh scripts/*.sh
  else
    skipped "devops: shellcheck" "not installed: brew install shellcheck"
  fi
  if have docker; then
    # syntax and interpolation only: placeholder values for the required variables, nothing printed
    # docker-compose.prod.yml is an overlay on docker-compose.yml, not a file of its own
    local files
    for files in "docker-compose.yml" "docker-compose.yml docker-compose.prod.yml" "docker-compose.gcp.yml"; do
      # shellcheck disable=SC2046 # word splitting of $files is intended
      step "devops: compose config $files" env DOMAIN=example.test POSTGRES_PASSWORD=placeholder \
        docker compose --env-file .env.example $(printf -- '-f %s ' $files) config -q
    done
  else
    skipped "devops: docker compose config" "docker not installed"
  fi
}

for p in "${PARTS[@]}"; do
  case "$p" in
    # a part returns non-zero only when it could not start (cd failed); its steps record their own result
    backend|frontend|e2e|e2e-run|devops) "$p" || FAILED+=("$p (could not start)") ;;
    *) echo "Unknown part: $p (backend, frontend, e2e, e2e-run, devops)" >&2; exit 2 ;;
  esac
done

echo
if [ ${#FAILED[@]} -eq 0 ]; then echo "All checks passed"; else printf 'FAILED: %s\n' "${FAILED[@]}"; exit 1; fi
