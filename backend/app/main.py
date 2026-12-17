from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api import (
    admin,
    admin_covers,
    auth,
    calendar,
    error_guides,
    gradebook,
    lms,
    schedule,
    thumbnails,
    uploads,
    youtube,
)
from app.core.config import settings
from app.core.database import run_migrations

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    run_migrations()
    yield


app = FastAPI(
    title="VideoITK Web API",
    version="1.1.0",
    description="Teacher-centric Zoom -> YouTube -> SendPulse LMS automation platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(admin_covers.router)
app.include_router(error_guides.router)
app.include_router(lms.router)
app.include_router(thumbnails.router)
app.include_router(schedule.router)
app.include_router(youtube.router)
app.include_router(calendar.router)
app.include_router(gradebook.router)
app.include_router(uploads.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "videoitk-web"}


# ---------------------------------------------------------------------------
# Built frontend (single-process hosting without nginx, e.g. alwaysdata).
# Enabled only when FRONTEND_DIST points to `frontend/dist`; Docker setups keep using nginx.
# ---------------------------------------------------------------------------
def mount_frontend(target: FastAPI, dist_dir: Path) -> None:
    dist = dist_dir.resolve()
    index = dist / "index.html"

    @target.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(dist):
            # Hashed build assets never change -> cache forever; other files revalidate
            cache = "public, max-age=31536000, immutable" if full_path.startswith("assets/") else "no-cache"
            return FileResponse(candidate, headers={"Cache-Control": cache})
        if full_path.startswith("assets/"):
            raise HTTPException(status_code=404, detail="Not Found")
        # SPA fallback: unknown paths (e.g. /?invite=...) get index.html
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


if settings.FRONTEND_DIST is not None:
    mount_frontend(app, settings.FRONTEND_DIST)
