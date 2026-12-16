"""How much of the hosting plan's disk the site takes, and what takes it."""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings

CACHE_SECONDS = 3600
APP_DIR = Path(__file__).resolve().parents[3]  # the repository: code, Python packages, built frontend

_lock = threading.Lock()
_cached: Optional[Tuple[float, Dict[str, Any]]] = None


def _real(p: Path) -> str:
    return os.path.realpath(p)


def _part_of(path: str, data: str, backups: Optional[str]) -> str:
    def inside(folder: str) -> bool:
        return path.startswith(folder + os.sep)

    if inside(data):
        pieces = path[len(data) + 1 :].split(os.sep)
        if len(pieces) > 3 and pieces[0] == "users" and pieces[2] == "thumbnails":
            return "covers"
        # the SQLite file with its -wal and -shm; PostgreSQL is not among the files
        return "database" if len(pieces) == 1 and pieces[0].startswith("videoitk.db") else "other"
    if backups and inside(backups):
        return "backups"
    return "app" if inside(_real(APP_DIR)) else "other"


def _measure(db: Session) -> Dict[str, Any]:
    data = _real(settings.DATA_DIR)
    backups = _real(settings.BACKUP_DIR) if settings.BACKUP_DIR else None
    # The plan counts the whole home folder. Without it only our own data is measured (local development).
    roots: List[str] = [_real(settings.STORAGE_ROOT)] if settings.STORAGE_ROOT else [data, *([backups] if backups else [])]

    parts = dict.fromkeys(("covers", "database", "backups", "app", "other"), 0)
    for root in roots:
        for folder, _dirs, files in os.walk(root):  # links are not followed
            for name in files:
                path = os.path.join(folder, name)
                try:
                    parts[_part_of(path, data, backups)] += os.lstat(path).st_blocks * 512  # space on disk
                except OSError:  # deleted meanwhile
                    continue
    if db.get_bind().dialect.name == "postgresql":
        parts["database"] += int(db.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0)
    return {
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "used_bytes": sum(parts.values()),
        "limit_bytes": settings.STORAGE_LIMIT_MB * 1024 * 1024 or None,
        "parts": parts,
    }


def storage_usage(db: Session, refresh: bool = False) -> Dict[str, Any]:
    """Counted at most once an hour: it goes through thousands of files."""
    global _cached
    with _lock:
        if refresh or _cached is None or time.monotonic() - _cached[0] > CACHE_SECONDS:
            _cached = (time.monotonic(), _measure(db))
        return _cached[1]
