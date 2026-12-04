from __future__ import annotations

from typing import Generator
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from app.core.config import settings

connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

Base = declarative_base()


def run_lightweight_migrations() -> None:
    """Ensure new columns exist on existing databases created before updates."""
    insp = inspect(engine)
    if "thumbnails" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("thumbnails")}
        if "is_shared" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE thumbnails ADD COLUMN is_shared BOOLEAN NOT NULL DEFAULT FALSE"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
