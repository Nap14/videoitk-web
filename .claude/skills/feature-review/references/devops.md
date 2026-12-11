# Devops checklist: bash deploy scripts, Docker, Compose, Caddy, nginx, GitHub Actions

Sources: Docker docs "Building best practices", Compose file reference, ShellCheck wiki,
Google Shell Style Guide, GitHub Actions "Security hardening for GitHub Actions", Caddy docs.
`shellcheck` and `docker compose config` run in `scripts/check.sh devops`.

## Bash
- `set -euo pipefail` at the top. With `pipefail`, `cmd | grep -q` can fail at random (grep exits early,
  the writer gets SIGPIPE): use `grep … >/dev/null` instead.
- All variable expansions quoted; paths with spaces survive. `local` in functions.
- Destructive commands (`rm -rf`, `DROP`, `restore`) guard against empty variables (`${VAR:?}`) and run
  only after an explicit confirmation or a flag.
- Idempotent: running a setup or deploy script twice does not break anything.
- Errors print what failed and what to do, in the same language as nearby messages.
- No secrets in the script, in `set -x` output or in command lines visible in `ps`; secrets come from
  env files that are git-ignored.

## Deploy (project specific, see project-rules.md)
- Backup step before deploy stays mandatory and is checked (archive contains the DB dump). Never skip it
  on error, never move it after the code update.
- Deploy refuses any branch other than `main` and a dirty tree.
- After a deploy, the script or the instructions verify the live site (health endpoint, changed endpoint).
- Migrations run before the new code serves traffic; a failed migration stops the deploy.
- Restore path exists and is documented for every new kind of stored data.

## Docker and Compose
- Base images pinned to a version (`python:3.12-slim`, not `latest`); multi-stage build when build tools
  are not needed at runtime; `.dockerignore` keeps `.env`, `data/`, `node_modules` out of the context.
- Runs as a non-root user; only needed ports exposed; data in named volumes.
- `restart` policy and healthchecks for long-running services; `depends_on` with `condition:
  service_healthy` where start order matters.
- Required variables use `${VAR:?message}`; no default for secrets.

## Web servers (Caddy, nginx)
- HTTPS only, HTTP redirects; security headers (HSTS, `X-Content-Type-Options`, frame options or CSP)
  are not removed. SPA fallback does not swallow `/api` 404s.
- Upload size limits match the backend's limits.

## GitHub Actions
- Actions pinned to a major version or SHA from trusted publishers; minimal `permissions:` (default
  `contents: read`).
- No secrets in logs; `pull_request_target` is not used with untrusted code checkout.
- CI mirrors `scripts/check.sh` so local and CI results agree.

## Repository hygiene
- `.gitignore` still covers `.env*`, `backend/data/`, client secrets, tokens, Playwright output.
- No generated or local-only files committed (`dist/`, `.venv/`, `*.db`, `.idea/`).
