# Project rules (decisions already made, so a change that breaks one is a blocker)

## Product
- Small app: a few teachers, about 10 concurrent users. Prefer the simplest design that works.
  Flag over-engineering (queues, caches, abstractions for one caller) as important.
- Roles: teacher, admin, superadmin. Superadmin is granted only via DB/CLI (`python -m app.cli`), never
  through the API or UI. Registration is invite-only (invite types: teacher, admin, preview).
- Preview mode works without login and must never expose real data, tokens or write endpoints.

## Time
- Lessons are defined in Ukrainian time. Slots are stored as **Europe/Kyiv wall-clock time plus a tz
  name**, not UTC and not teacher-local time. Teachers may be in other timezones; the lesson stays at
  the same Kyiv time. All new time logic goes through the school timezone helpers.
- Matching Zoom recording folders to lessons correctly is the top priority: any change to
  `schedule_matcher.py`, `calendar_parser.py` or folder scanning needs tests for edge cases
  (midnight, DST switch, teacher abroad).

## Secrets and config
- Google OAuth client (`GOOGLE_CLIENT_ID/SECRET`) only from environment variables. No upload via UI,
  no DB storage, no encrypted file.
- Gemini API key: admin/superadmin setting in the UI, stored Fernet-encrypted in the DB, no `.env`
  fallback.
- Other per-user secrets (YouTube tokens and similar) are encrypted at rest via `core/secret_store.py`.
- No environment variable names in user-facing text (UI, API error `detail`). Logs and CLI may name them.
- No secrets, real emails, names or other personal data in code, tests, fixtures, docs or commit
  messages: the repository is public. Test credentials live only in git-ignored `e2e/.env`.

## Database
- Local dev uses SQLite, production uses PostgreSQL 17. Every query and migration must work on both
  (`tests/test_db_portability.py`). No dialect-only SQL without a branch for the other dialect.
- Schema changes only through Alembic revisions in `backend/app/migrations/versions/`, one head.

## Deploy
- Only `main` is deployed. `deploy/alwaysdata/deploy.sh` takes a backup of server data and the DB
  before deploying and stops if the backup is incomplete: never weaken or skip that step.
- The deploy builds the frontend from the local working tree, so the tree must be clean.
- `e2e/` is never deployed (sparse checkout excludes it).
- Restarting over SSH does not restart the web app on alwaysdata (different host); a deploy must be
  verified on the live site.

## Process
- Every UI change gets a Playwright spec that follows `e2e/README.md`.
- Commits have no `Co-Authored-By` lines for AI tools.
