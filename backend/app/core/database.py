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
    table_names = insp.get_table_names()

    if "thumbnails" in table_names:
        cols = {c["name"] for c in insp.get_columns("thumbnails")}
        if "is_shared" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE thumbnails ADD COLUMN is_shared BOOLEAN NOT NULL DEFAULT FALSE"))

    if "users" in table_names:
        u_cols = {c["name"] for c in insp.get_columns("users")}
        if "schedule_utc_migrated" not in u_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN schedule_utc_migrated BOOLEAN NOT NULL DEFAULT FALSE"))
            # Convert pre-existing local-timezone schedule slots to UTC once
            from app.models.entities import ScheduleSlot, User
            from app.services.schedule_matcher import convert_weekly_slot_tz

            with SessionLocal() as db:
                legacy_users = db.query(User).filter(User.schedule_utc_migrated.is_(False)).all()
                for u in legacy_users:
                    tz_name = u.timezone or "Europe/Kyiv"
                    slots = db.query(ScheduleSlot).filter(ScheduleSlot.user_id == u.id).all()
                    for s in slots:
                        utc_day, utc_time = convert_weekly_slot_tz(s.day_of_week, s.start_time, tz_name, "UTC")
                        s.day_of_week = utc_day
                        s.start_time = utc_time
                    u.schedule_utc_migrated = True
                db.commit()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
