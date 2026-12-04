#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "🚀 Запуск VideoITK Web (локальний режим)..."

if [ ! -d "backend/.venv" ]; then
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -r backend/requirements.txt
fi

if [ ! -d "frontend/node_modules" ]; then
  npm --prefix frontend install
fi

trap 'kill 0' EXIT

(cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000) &
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 &

echo "✅ Кабінет викладача відкриється на http://localhost:5173 (API: http://localhost:8000)"
wait
