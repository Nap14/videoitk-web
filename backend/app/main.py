from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, lms, schedule, thumbnails, uploads, youtube
from app.core.config import settings
from app.core.database import Base, engine, run_lightweight_migrations

Base.metadata.create_all(bind=engine)
run_lightweight_migrations()

app = FastAPI(
    title="VideoITK Web API",
    version="1.0.0",
    description="Teacher-centric Zoom -> YouTube -> SendPulse LMS automation platform",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(lms.router)
app.include_router(thumbnails.router)
app.include_router(schedule.router)
app.include_router(youtube.router)
app.include_router(uploads.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "videoitk-web"}
