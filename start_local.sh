#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "🚀 Запуск VideoITK Web (локальний режим)..."

# Python 3.12 virtualenv for the backend (recreated automatically if it is missing)
if [ ! -x "backend/.venv/bin/python" ]; then
  PY=$(command -v python3.12 || command -v python3)
  "$PY" -m venv backend/.venv
  backend/.venv/bin/pip install --upgrade pip
  backend/.venv/bin/pip install -r backend/requirements.txt
fi

if [ ! -d "frontend/node_modules" ]; then
  npm --prefix frontend install
fi

trap 'kill 0' EXIT

# The backend reads ./.env (if present) itself; without it, it uses SQLite in backend/data
# and generates secret keys into backend/data/secrets on first start.
(cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000) &
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 &

echo "✅ Кабінет викладача відкриється на http://localhost:5173 (API: http://localhost:8000)"
wait
