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
