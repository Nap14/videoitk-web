# VideoITK Web

A web app for teachers at an online school: it takes Zoom lesson recordings, uploads them to YouTube
and links them to the right lessons in the SendPulse LMS.

Each teacher works in a private account with their own schedule, LMS course IDs, cover images and upload history.
The interface is in Ukrainian.

## Features

- **Invite-only accounts.** There is no open sign-up: an admin sends an invite link.
  Invite types:
  - **teacher**: a regular account; one link can be for up to 50 people;
  - **admin**: manages the school's settings and invites;
  - **preview**: a reusable link that opens a demo without signing in.
- **Preview mode.** A preview link opens the full interface with random demo data, running entirely in the browser.
  Nothing is saved and nothing is sent to the server, YouTube or the LMS.
- **Weekly schedule** in the school's time zone, shown in the teacher's own time zone.
  A clock in the header warns when the computer's time zone differs.
- **Zoom folder matching.** Pick a folder of Zoom recordings, and each video is matched to its lesson
  by the recording time. Parts of one lesson are grouped (Ч1, Ч2).
- **YouTube upload.** Resumable upload straight from the browser in 8 MB chunks, with playlists and retries.
- **SendPulse LMS sync.** After an upload, the lesson's video buttons in the LMS are updated.
  A header indicator shows whether the LMS token is valid, expiring or expired.
- **Cover gallery.** Drag-and-drop thumbnails, automatically compressed under YouTube's 2 MB limit.
  Admins see every teacher's covers: they can join copies into one and delete those nobody uses.
- **Google Calendar sync** (behind a feature flag) to keep the schedule in step with the school calendar.
- **History and stats.** Upload history with CSV export, and usage stats for the superadmin,
  including how full the hosting plan's disk is (`STORAGE_LIMIT_MB`, `STORAGE_ROOT`).

## Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, Alembic. PostgreSQL in production, SQLite for local development.
- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS.
- **Tests:** pytest for the backend, Playwright for end-to-end tests (in `e2e/`).

## Running locally

The quickest way is the bundled script, which creates the virtualenv and installs dependencies on first run:

```bash
./start_local.sh
```

The app opens at http://localhost:5173 (API at http://localhost:8000).
Without a `.env` file, the backend uses SQLite in `backend/data` and generates its secret keys on first start.

There is no open sign-up, so create your own account first (it asks for a password):

```bash
cd backend
.venv/bin/python -m app.cli create-user --email you@example.com --name "Your Name" --role superadmin
```

API docs (Swagger) are at http://localhost:8000/docs. To open them, set `SWAGGER_LOGIN` and `SWAGGER_PASSWORD`
in `.env` and restart the backend: without both the page does not exist.

Or start each part by hand:

```bash
# backend
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000

# frontend, in another terminal
cd frontend
npm install
npm run dev
```

## Running with Docker

```bash
cp .env.example .env   # then fill in the values
docker compose up -d --build
```

The app is served at http://localhost:8080, with PostgreSQL in its own container.

## Configuration

All settings come from environment variables; see `.env.example` for the full list.
To connect YouTube and Google Calendar, create an OAuth client of type "Web application" in the
[Google Cloud Console](https://console.cloud.google.com/). Then:

- put its ID and secret in `.env` (they cannot be changed from the website);
- add `https://<your-domain>/api/youtube/oauth/callback` as an authorized redirect URI;
- for the gradebook (Google Sheets), enable the **Google Sheets API** and also add
  `https://<your-domain>/api/gradebook/oauth/callback`;
- add your domain as an authorized JavaScript origin.

## Tests

```bash
cd backend && .venv/bin/python -m pytest      # backend
cd e2e && npm install && npm test             # end-to-end, see e2e/README.md
```

`scripts/check.sh` runs the whole quality gate: ruff, pytest and Alembic checks for the backend,
ESLint and the build for the frontend, ESLint and types for e2e, shellcheck and `docker compose config`
for deployment files. Add `E2E=1` to include the Playwright run, or name parts
(`scripts/check.sh backend frontend`). Backend linting needs `pip install -r backend/requirements-dev.txt`.
GitHub Actions (`.github/workflows/ci.yml`) runs the same checks on every push and pull request,
with the backend tests on both SQLite and PostgreSQL.

## Deployment

Deployment guides are in `deploy/`:

- `deploy/alwaysdata` covers shared hosting;
- `deploy/gcp` covers a VPS with Docker and Caddy.
