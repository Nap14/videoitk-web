"""Behaviour that must be identical on SQLite and PostgreSQL (run with TEST_DATABASE_URL for Postgres)."""
from __future__ import annotations

from app.core.database import SessionLocal
from app.models.entities import UploadRecord, User


def test_overlong_strings_are_cut_to_column_length(client, make_user) -> None:
    headers = make_user()
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == headers["X-Test-Email"]).one()
        rec = UploadRecord(user_id=user.id, folder_name="x", youtube_details="e" * 2000)
        db.add(rec)
        db.commit()  # Postgres would raise StringDataRightTruncation without the guard
        assert len(rec.youtube_details) == 512 and rec.youtube_details.endswith("…")
        rec.lms_details = "l" * 900
        db.commit()
        db.refresh(rec)
        assert len(rec.lms_details) == 512



def test_copy_from_sqlite_replace(tmp_path) -> None:
    """--replace refills a non-empty target; without it the copy refuses. Uses its own Postgres DB."""
    import os
    import sqlite3
    import subprocess
    import sys
    import uuid

    import pytest
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from app.core.config import settings

    if settings.is_sqlite:
        pytest.skip("copy-from-sqlite targets PostgreSQL (TEST_DATABASE_URL)")
    name = f"copytest_{uuid.uuid4().hex[:8]}"
    admin = create_engine(settings.DATABASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(settings.DATABASE_URL).set(database=name).render_as_string(hide_password=False)
    env = {**os.environ, "DATABASE_URL": url, "DATA_DIR": str(settings.DATA_DIR)}
    run = lambda *extra: subprocess.run(  # noqa: E731, S603
        [sys.executable, "-m", "app.cli", "copy-from-sqlite", "--source", str(src), *extra],
        env=env, capture_output=True, text=True,
    )
    try:
        src = tmp_path / "src.db"
        sqlite3.connect(src).close()
        env_src = {**env, "DATABASE_URL": f"sqlite:///{src}"}
        subprocess.run([sys.executable, "-m", "app.cli", "list-users"], env=env_src, check=True, capture_output=True)
        with sqlite3.connect(src) as c:
            c.execute(
                "INSERT INTO users (id, email, name, password_hash, role, timezone, lms_token_encrypted, "
                "lms_last_error, google_calendar_sync_enabled, google_calendar_id, created_at) VALUES "
                "(7, 'only@itk.ua', 'Only', 'h', 'teacher', 'Europe/Kyiv', '', '', 0, 'primary', '2026-12-01 10:00:00')"
            )
            c.execute("UPDATE error_guides SET title = 'Edited' WHERE id = 1")
            guides = c.execute("SELECT COUNT(*) FROM error_guides").fetchone()[0]
        first = run()  # empty target (only the starting guides)
        assert first.returncode == 0, first.stderr
        second = run()
        assert second.returncode != 0 and "--replace" in second.stderr
        assert run("--replace").returncode == 0
        eng = create_engine(url)
        with eng.connect() as c:
            assert c.execute(text("SELECT email FROM users")).scalars().all() == ["only@itk.ua"]
            assert c.execute(text("SELECT title FROM error_guides WHERE id = 1")).scalar() == "Edited"
            assert c.execute(text("SELECT COUNT(*) FROM error_guides")).scalar() == guides
            assert c.execute(text("SELECT nextval(pg_get_serial_sequence('users','id'))")).scalar() == 8
        eng.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_run_migrations_without_seed_leaves_tables_empty(tmp_path) -> None:
    """copy-from-sqlite relies on run_migrations(seed=False) not pre-populating school_settings."""
    import os
    import sqlite3
    import subprocess
    import sys

    from app.core.config import settings

    db_path = tmp_path / "fresh.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}", "DATA_DIR": str(settings.DATA_DIR)}
    subprocess.run(  # noqa: S603
        [sys.executable, "-c", "from app.core.database import run_migrations; run_migrations(seed=False)"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    with sqlite3.connect(db_path) as c:
        assert c.execute("SELECT COUNT(*) FROM school_settings").fetchone()[0] == 0
