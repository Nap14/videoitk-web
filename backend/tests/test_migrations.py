"""Run the real Alembic migrations against throwaway SQLite files."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config

from app.core.database import MIGRATIONS_DIR


def _cfg(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_utc_slots_are_converted_to_school_time_without_losing_data(tmp_path) -> None:
    db = tmp_path / "old.db"
    cfg = _cfg(f"sqlite:///{db}")
    command.upgrade(cfg, "0001_baseline")

    con = sqlite3.connect(db)
    now = "2026-12-01 10:00:00"
    con.execute("INSERT INTO users (id,email,name,password_hash,created_at) VALUES (1,'a@a','A','x',?)", (now,))
    con.execute("INSERT INTO thumbnails (id,user_id,name,storage_filename,created_at) VALUES (5,1,'t.png','f.png',?)", (now,))
    # Kyiv 18:00 Monday stored as UTC using *today's* offset (what the old code did)
    utc_hour = 18 - int(datetime.now(ZoneInfo("Europe/Kyiv")).utcoffset().total_seconds() // 3600)
    con.execute(
        "INSERT INTO schedule_slots (id,user_id,day_of_week_utc,start_time_utc,course_name,thumbnail_id) "
        "VALUES (1,1,'Monday',?, 'Python', 5)",
        (f"{utc_hour:02d}:00:00.000000",),
    )
    con.execute("INSERT INTO upload_records (id,user_id,folder_name,created_at,updated_at) VALUES (1,1,'f',?,?)", (now, now))
    con.commit()
    con.close()

    command.upgrade(cfg, "head")

    con = sqlite3.connect(db)
    row = con.execute("SELECT day_of_week, start_time, timezone, thumbnail_id, course_name FROM schedule_slots").fetchone()
    assert row == ("Monday", "18:00:00.000000", "Europe/Kyiv", 5, "Python")
    assert con.execute("SELECT count(*) FROM thumbnails").fetchone()[0] == 1  # no cascade loss
    assert con.execute("SELECT count(*) FROM upload_records").fetchone()[0] == 1
    cols = {r[1] for r in con.execute("PRAGMA table_info(schedule_slots)")}
    assert "start_time_utc" not in cols and "invites" in {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    con.close()

    command.downgrade(cfg, "0001_baseline")  # downgrade path works too
    con = sqlite3.connect(db)
    assert con.execute("SELECT start_time_utc FROM schedule_slots").fetchone()[0].startswith(f"{utc_hour:02d}:00")
    con.close()


def test_upgrade_tolerates_invites_table_created_by_create_all(tmp_path) -> None:
    """Regression: a dev server running an older main.py (create_all) could create `invites` first."""
    from sqlalchemy import create_engine

    from app.models.entities import Invite

    db = tmp_path / "pre.db"
    url = f"sqlite:///{db}"
    cfg = _cfg(url)
    command.upgrade(cfg, "0001_baseline")
    eng = create_engine(url)
    Invite.__table__.create(eng)  # what create_all did
    eng.dispose()

    command.upgrade(cfg, "head")
    con = sqlite3.connect(db)
    assert con.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0010_resolved_problem"
    idx = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE tbl_name='invites' AND type='index'")}
    assert {"ix_invites_id", "ix_invites_token_hash"} <= idx
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "course_aliases" in tables
    u_cols = {r[1] for r in con.execute("PRAGMA table_info(users)")}
    assert {"google_calendar_id", "google_calendar_name", "google_calendar_email"} <= u_cols
    ss_cols = {r[1] for r in con.execute("PRAGMA table_info(school_settings)")}
    assert "calendar_admin_email" in ss_cols
    con.close()

    command.downgrade(cfg, "0002_local_time_slots")
    con = sqlite3.connect(db)
    tables_after = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "course_aliases" not in tables_after
    con.close()


def test_school_settings_row_exists_after_startup(client) -> None:
    """Created once at startup, so parallel first requests can't race to insert it."""
    from app.core.database import SessionLocal
    from app.models.entities import SchoolSettings

    with SessionLocal() as db:
        assert db.query(SchoolSettings).filter(SchoolSettings.id == 1).count() == 1


def test_used_invites_stay_used_after_the_places_migration(tmp_path) -> None:
    db = tmp_path / "invites.db"
    cfg = _cfg(f"sqlite:///{db}")
    command.upgrade(cfg, "0007_user_features")
    con = sqlite3.connect(db)
    now = "2026-12-01 10:00:00"
    for i, used in ((1, now), (2, None)):
        con.execute(
            "INSERT INTO invites (id,token_hash,role,created_at,expires_at,used_at) VALUES (?,?,'teacher',?,?,?)",
            (i, f"h{i}", now, now, used),
        )
    con.commit()
    con.close()

    command.upgrade(cfg, "head")
    con = sqlite3.connect(db)
    assert con.execute("SELECT id, max_uses, used_count FROM invites ORDER BY id").fetchall() == [(1, 1, 1), (2, 1, 0)]
    con.close()
