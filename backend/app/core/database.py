from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Iterator

from sqlalchemy import Connection, create_engine, event, inspect, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.config import settings

logger = logging.getLogger("videoitk.db")

if settings.is_sqlite:
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")  # readers don't block the writer (several teachers at once)
        cur.close()
else:
    engine = create_engine(
        settings.DATABASE_URL,
        future=True,
        pool_pre_ping=True,  # survive DB restarts / idle connection drops on hosted Postgres
        # one uvicorn worker, ~10 teachers: a few connections are plenty and keep RAM low
        # (alwaysdata allows 50 connections per DB user)
        pool_size=3,
        max_overflow=4,
        pool_recycle=1800,
    )

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

Base = declarative_base()

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
BASELINE_REVISION = "0001_baseline"


def _alembic_config():  # type: ignore[no-untyped-def]
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))
    return cfg


def run_migrations(*, seed: bool = True) -> None:
    """
    Brings the database schema to the latest Alembic revision.
    - Fresh DB: creates everything via migrations.
    - DB created before Alembic was introduced: applies the old in-code SQLite fixes, stamps the
      baseline revision, then upgrades normally.
    """
    from alembic import command

    from app.core.secret_store import reencrypt_secret_files

    cfg = _alembic_config()
    tables = set(inspect(engine).get_table_names())
    if "alembic_version" not in tables and "users" in tables:
        logger.info("Existing pre-Alembic database detected: applying legacy fixes and stamping baseline")
        run_legacy_pre_alembic_migrations()
        command.stamp(cfg, BASELINE_REVISION)

    command.upgrade(cfg, "head")
    if seed:
        ensure_school_settings_row()

    _reencrypt_user_lms_tokens()
    n = reencrypt_secret_files()
    if n:
        logger.info("Re-encrypted %d secret file(s) with the current SECRET_ENCRYPTION_KEY", n)


def ensure_school_settings_row() -> None:
    """The single school_settings row is created here, at startup (one process), and not lazily by the
    first requests: on a fresh database several parallel requests raced to insert it and all but one
    failed with a UNIQUE error (500 on login)."""
    from app.services.lms_service import get_school_settings

    with SessionLocal() as db:
        get_school_settings(db)


def _reencrypt_user_lms_tokens() -> None:
    from app.core.secret_store import decrypt_str, encrypt_str, needs_reencryption

    with engine.begin() as conn:
        rows = conn.execute(text("SELECT id, lms_token_encrypted FROM users")).all()
        for uid, enc in rows:
            if enc and needs_reencryption(enc):
                plain = decrypt_str(enc)
                if plain:
                    conn.execute(
                        text("UPDATE users SET lms_token_encrypted = :v WHERE id = :id"),
                        {"v": encrypt_str(plain), "id": uid},
                    )
        insp = inspect(conn)
        if insp.has_table("school_settings") and "gemini_api_key_encrypted" in {
            c["name"] for c in insp.get_columns("school_settings")
        }:
            for sid, enc in conn.execute(text("SELECT id, gemini_api_key_encrypted FROM school_settings")).all():
                if enc and needs_reencryption(enc):
                    plain = decrypt_str(enc)
                    if plain:
                        conn.execute(
                            text("UPDATE school_settings SET gemini_api_key_encrypted = :v WHERE id = :id"),
                            {"v": encrypt_str(plain), "id": sid},
                        )


@contextmanager
def _legacy_fk_off_conn() -> Iterator[Connection]:
    """
    Table rebuilds (DROP + RENAME) must run with SQLite foreign keys OFF, otherwise dropping `users`
    would cascade-delete thumbnails/slots. The PRAGMA only works outside a transaction.
    """
    with engine.connect() as conn:
        if settings.is_sqlite:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()
        try:
            with conn.begin():
                yield conn
        finally:
            if settings.is_sqlite:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
                conn.commit()


def run_legacy_pre_alembic_migrations() -> None:
    """
    (Pre-Alembic) Seamlessly upgrades old local SQLite schemas to the baseline revision:
    - Moves legacy YouTube OAuth tokens out of `users` into encrypted `secret_store`
      (the legacy client secret column is dropped: the OAuth client now comes only from .env)
    - Drops legacy `lms_school_id`, `youtube_client_secret_json`, `youtube_token_json` from `users`
    - Encrypts `lms_token` into `lms_token_encrypted`
    - Rebuilds `schedule_slots` with proper SQL `TIME` column `start_time_utc` and pure FK `thumbnail_id`
    """
    from app.core.secret_store import (
        encrypt_str,
        get_shared_youtube_token,
        save_user_youtube_token,
    )

    # Trigger automatic migration of any legacy plaintext files in data/shared/
    get_shared_youtube_token()

    insp = inspect(engine)
    table_names = set(insp.get_table_names())

    if "thumbnails" in table_names:
        t_cols = {c["name"] for c in insp.get_columns("thumbnails")}
        if "is_shared" not in t_cols:
            with _legacy_fk_off_conn() as conn:
                conn.execute(text("ALTER TABLE thumbnails ADD COLUMN is_shared BOOLEAN NOT NULL DEFAULT FALSE"))

    if "school_settings" in table_names:
        ss_cols = {c["name"] for c in insp.get_columns("school_settings")}
        if "shared_youtube_channel_title" not in ss_cols:
            with _legacy_fk_off_conn() as conn:
                conn.execute(text("ALTER TABLE school_settings ADD COLUMN shared_youtube_channel_title VARCHAR(255)"))

    is_sqlite = settings.DATABASE_URL.startswith("sqlite")

    # 1. Migrate legacy `users` table if old columns exist
    if "users" in table_names:
        u_cols = {c["name"] for c in insp.get_columns("users")}
        needs_user_rebuild = (
            "lms_token_encrypted" not in u_cols
            or "youtube_client_secret_json" in u_cols
            or "youtube_token_json" in u_cols
            or "lms_school_id" in u_cols
        )
        if needs_user_rebuild and is_sqlite:
            with _legacy_fk_off_conn() as conn:
                rows = conn.execute(text("SELECT * FROM users")).mappings().all()
                migrated_users = []
                fallback_school_id = ""
                shared_ch_title = None

                for r in rows:
                    uid = r["id"]
                    if r.get("youtube_token_json"):
                        try:
                            save_user_youtube_token(uid, json.loads(r["youtube_token_json"]))
                        except Exception as exc:
                            logger.warning("Legacy YouTube token of user %s not migrated: %s", uid, exc)
                    if r.get("youtube_channel_title") and not shared_ch_title:
                        shared_ch_title = r["youtube_channel_title"]
                    if r.get("lms_school_id") and not fallback_school_id:
                        fallback_school_id = str(r["lms_school_id"]).strip()

                    raw_lms = r.get("lms_token_encrypted") or encrypt_str(r.get("lms_token") or "")
                    migrated_users.append(
                        {
                            "id": uid,
                            "email": r["email"],
                            "name": r["name"],
                            "password_hash": r["password_hash"],
                            "role": r.get("role") or "teacher",
                            "timezone": r.get("timezone") or "Europe/Kyiv",
                            "lms_token_encrypted": raw_lms,
                            "lms_token_updated_at": r.get("lms_token_updated_at"),
                            "lms_last_api_ok": r.get("lms_last_api_ok"),
                            "lms_last_checked_at": r.get("lms_last_checked_at"),
                            "lms_last_error": r.get("lms_last_error") or "",
                            "youtube_channel_title": r.get("youtube_channel_title"),
                            "google_calendar_sync_enabled": bool(r.get("google_calendar_sync_enabled", False)),
                            "created_at": r.get("created_at"),
                        }
                    )

                if fallback_school_id and "school_settings" in table_names:
                    conn.execute(
                        text(
                            "UPDATE school_settings SET lms_school_id = :sid "
                            "WHERE id = 1 AND (lms_school_id IS NULL OR lms_school_id = '')"
                        ),
                        {"sid": fallback_school_id},
                    )
                if shared_ch_title and "school_settings" in table_names:
                    conn.execute(
                        text(
                            "UPDATE school_settings SET shared_youtube_channel_title = :t "
                            "WHERE id = 1 AND shared_youtube_channel_title IS NULL"
                        ),
                        {"t": shared_ch_title},
                    )

                conn.execute(
                    text(
                        """
                        CREATE TABLE users_new (
                            id INTEGER NOT NULL PRIMARY KEY,
                            email VARCHAR(255) NOT NULL UNIQUE,
                            name VARCHAR(255) NOT NULL,
                            password_hash VARCHAR(255) NOT NULL,
                            role VARCHAR(32) NOT NULL DEFAULT 'teacher',
                            timezone VARCHAR(64) NOT NULL DEFAULT 'Europe/Kyiv',
                            lms_token_encrypted TEXT NOT NULL DEFAULT '',
                            lms_token_updated_at DATETIME,
                            lms_last_api_ok BOOLEAN,
                            lms_last_checked_at DATETIME,
                            lms_last_error VARCHAR(512) NOT NULL DEFAULT '',
                            youtube_channel_title VARCHAR(255),
                            google_calendar_sync_enabled BOOLEAN NOT NULL DEFAULT 0,
                            created_at DATETIME NOT NULL
                        )
                        """
                    )
                )
                for mu in migrated_users:
                    conn.execute(
                        text(
                            """
                            INSERT INTO users_new (
                                id, email, name, password_hash, role, timezone,
                                lms_token_encrypted, lms_token_updated_at, lms_last_api_ok,
                                lms_last_checked_at, lms_last_error, youtube_channel_title,
                                google_calendar_sync_enabled, created_at
                            ) VALUES (
                                :id, :email, :name, :password_hash, :role, :timezone,
                                :lms_token_encrypted, :lms_token_updated_at, :lms_last_api_ok,
                                :lms_last_checked_at, :lms_last_error, :youtube_channel_title,
                                :google_calendar_sync_enabled, :created_at
                            )
                            """
                        ),
                        mu,
                    )
                conn.execute(text("DROP TABLE users"))
                conn.execute(text("ALTER TABLE users_new RENAME TO users"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_id ON users (id)"))

    # 2. Migrate legacy `schedule_slots` table if old columns exist (`start_time` string or `thumbnail_name_hint`)
    insp = inspect(engine)
    if "schedule_slots" in insp.get_table_names():
        s_cols = {c["name"] for c in insp.get_columns("schedule_slots")}
        needs_slots_rebuild = "start_time_utc" not in s_cols or "thumbnail_name_hint" in s_cols
        if needs_slots_rebuild and is_sqlite:
            with _legacy_fk_off_conn() as conn:
                old_slots = conn.execute(text("SELECT * FROM schedule_slots")).mappings().all()
                conn.execute(
                    text(
                        """
                        CREATE TABLE schedule_slots_new (
                            id INTEGER NOT NULL PRIMARY KEY,
                            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                            day_of_week_utc VARCHAR(16) NOT NULL,
                            start_time_utc TIME NOT NULL,
                            source_timezone VARCHAR(64) NOT NULL DEFAULT 'Europe/Kyiv',
                            duration_minutes INTEGER NOT NULL DEFAULT 50,
                            course_name VARCHAR(255) NOT NULL,
                            lms_course_id VARCHAR(64) NOT NULL DEFAULT '',
                            thumbnail_id INTEGER REFERENCES thumbnails(id) ON DELETE SET NULL,
                            color VARCHAR(32) NOT NULL DEFAULT '#3b82f6',
                            external_event_series_id VARCHAR(255),
                            CONSTRAINT uq_user_day_time_utc UNIQUE (user_id, day_of_week_utc, start_time_utc)
                        )
                        """
                    )
                )
                for s in old_slots:
                    raw_t = str(s.get("start_time_utc") or s.get("start_time") or "12:00").strip()
                    parts = raw_t.split(":")
                    hh = int(parts[0]) if len(parts) >= 1 and parts[0].isdigit() else 12
                    mm = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
                    sql_time_str = f"{hh:02d}:{mm:02d}:00.000000"

                    conn.execute(
                        text(
                            """
                            INSERT OR IGNORE INTO schedule_slots_new (
                                id, user_id, day_of_week_utc, start_time_utc, source_timezone,
                                duration_minutes, course_name, lms_course_id, thumbnail_id,
                                color, external_event_series_id
                            ) VALUES (
                                :id, :user_id, :day_utc, :time_utc, :src_tz,
                                :dur, :cname, :lms_cid, :thumb_id, :color, :ext_id
                            )
                            """
                        ),
                        {
                            "id": s["id"],
                            "user_id": s["user_id"],
                            "day_utc": s.get("day_of_week_utc") or s.get("day_of_week") or "Monday",
                            "time_utc": sql_time_str,
                            "src_tz": s.get("source_timezone") or "Europe/Kyiv",
                            "dur": s.get("duration_minutes") or 50,
                            "cname": s["course_name"],
                            "lms_cid": s.get("lms_course_id") or "",
                            "thumb_id": s.get("thumbnail_id"),
                            "color": s.get("color") or "#3b82f6",
                            "ext_id": s.get("external_event_series_id"),
                        },
                    )
                conn.execute(text("DROP TABLE schedule_slots"))
                conn.execute(text("ALTER TABLE schedule_slots_new RENAME TO schedule_slots"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_schedule_slots_id ON schedule_slots (id)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_schedule_slots_user_id ON schedule_slots (user_id)"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
