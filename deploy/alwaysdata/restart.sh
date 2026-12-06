#!/usr/bin/env bash
# Stops the running app; alwaysdata starts it again on the next request.
# (If the site doesn't come back: admin panel → Web → Sites → ⟳ Restart.)
pkill -u "$(whoami)" -f 'uvicorn app.main:app' && echo "==> Застосунок перезапуститься при наступному запиті" || echo "==> Застосунок не був запущений"
