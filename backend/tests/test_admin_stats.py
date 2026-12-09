from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

from app.core.database import SessionLocal
from app.models.entities import ScheduleSlot, UploadRecord, User


def _uid(email: str) -> int:
    with SessionLocal() as db:
        return db.query(User).filter(User.email == email).one().id


def test_stats_superadmin_only(client, make_user) -> None:
    for role in ("teacher", "admin"):
        assert client.get("/api/admin/stats", headers=make_user(role=role)).status_code == 403
    assert client.get("/api/admin/stats").status_code == 401


def test_stats_counts_per_teacher(client, make_user) -> None:
    boss = make_user(role="superadmin")
    t = make_user()
    uid = _uid(t["X-Test-Email"])
    old = datetime.now(timezone.utc) - timedelta(days=90)
    with SessionLocal() as db:
        db.add_all(
            [
                UploadRecord(user_id=uid, folder_name="a", youtube_status="uploaded", lms_status="synced"),
                UploadRecord(user_id=uid, folder_name="b", youtube_status="uploaded", created_at=old, updated_at=old),
                UploadRecord(user_id=uid, folder_name="c", youtube_status="failed"),
                ScheduleSlot(user_id=uid, day_of_week="Monday", start_time=time(18, 0), course_name="Python"),
            ]
        )
        db.commit()

    r = client.get("/api/admin/stats", headers=boss)
    assert r.status_code == 200, r.text
    body = r.json()
    row = next(x for x in body["teachers"] if x["id"] == uid)
    assert row["videos_total"] == 2 and row["videos_recent"] == 1 and row["videos_failed"] == 1
    assert row["lms_synced"] == 1 and row["last_lms_sync_at"]
    assert row["schedule_slots"] == 1 and row["active_recently"] is True
    assert row["last_upload_at"].startswith(datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    assert "lms_token_encrypted" not in row and "password_hash" not in row
    assert body["totals"]["videos_total"] >= 2 and body["totals"]["using_lms"] >= 1
