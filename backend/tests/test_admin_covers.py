from __future__ import annotations

import io
from datetime import datetime, time, timedelta, timezone
from typing import Iterator

import pytest
from PIL import Image

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.entities import CourseAlias, ScheduleSlot, Thumbnail, UploadRecord, User
from app.services import storage_service


@pytest.fixture(autouse=True)
def _no_shared_covers_left(client) -> Iterator[None]:
    """The database is one for the whole run: a shared cover would appear in other tests' lists."""
    yield
    with SessionLocal() as db:
        db.query(Thumbnail).filter(Thumbnail.is_shared.is_(True)).delete()
        db.commit()


def _png(color: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), color).save(buf, "PNG")
    return buf.getvalue()


def _upload(client, hdr, name: str, color: str) -> int:
    r = client.post("/api/thumbnails", headers=hdr, files=[("files", (name, _png(color), "image/png"))])
    assert r.status_code == 200, r.text
    return r.json()["uploaded"][0]["id"]


def _uid(hdr) -> int:
    with SessionLocal() as db:
        return db.query(User).filter(User.email == hdr["X-Test-Email"]).one().id


def _add(*rows) -> list[int]:
    with SessionLocal() as db:
        db.add_all(rows)
        db.commit()
        return [r.id for r in rows]


def _slot(hdr, cover: int) -> ScheduleSlot:
    return ScheduleSlot(
        user_id=_uid(hdr), day_of_week="Monday", start_time=time(18, 0), course_name="Python", thumbnail_id=cover
    )


def _file(cover_id: int):
    with SessionLocal() as db:
        c = db.get(Thumbnail, cover_id)
        return settings.user_thumbnails_dir(c.user_id) / c.storage_filename


def _listed(client, hdr) -> dict:
    r = client.get("/api/admin/covers", headers=hdr)
    assert r.status_code == 200, r.text
    return {c["id"]: c for c in r.json()["covers"]}


def test_covers_are_for_admins_only(client, make_user) -> None:
    teacher = make_user()
    cover = _upload(client, teacher, "mine.png", "#010203")
    assert client.get("/api/admin/covers").status_code == 401
    assert client.get("/api/admin/covers", headers=teacher).status_code == 403
    assert client.post("/api/admin/covers/delete", headers=teacher, json={"ids": [cover]}).status_code == 403
    body = {"keep_id": cover, "remove_ids": [cover + 1]}
    assert client.post("/api/admin/covers/merge", headers=teacher, json=body).status_code == 403
    assert cover in _listed(client, make_user(role="admin"))


def test_list_shows_copies_and_who_uses_them(client, make_user) -> None:
    admin, a, b = make_user(role="admin"), make_user(), make_user()
    one, two = _upload(client, a, "py.png", "#111213"), _upload(client, b, "python.png", "#111213")
    other = _upload(client, b, "other.png", "#212223")
    _add(_slot(a, one))

    covers = _listed(client, admin)
    assert covers[one]["copy_group"] == covers[two]["copy_group"] == min(one, two)
    assert covers[other]["copy_group"] is None
    assert len(covers[one]["used_by"]) == 1 and covers[two]["used_by"] == []


def test_merge_moves_everything_to_the_cover_that_stays(client, make_user) -> None:
    admin, a, b = make_user(role="admin"), make_user(), make_user()
    keep, gone = _upload(client, a, "py.png", "#313233"), _upload(client, b, "python.png", "#313233")
    old = datetime.now(timezone.utc) - timedelta(days=40)
    uid = _uid(b)
    (slot,) = _add(_slot(b, gone))
    (alias,) = _add(CourseAlias(user_id=uid, alias_key="py", thumbnail_id=gone))
    (record,) = _add(
        UploadRecord(user_id=uid, folder_name="x", lms_status="synced", thumbnail_id=gone, created_at=old, updated_at=old)
    )
    gone_file = _file(gone)

    r = client.post("/api/admin/covers/merge", headers=admin, json={"keep_id": keep, "remove_ids": [gone]})
    assert r.status_code == 200, r.text
    assert r.json()["freed_bytes"] > 0

    with SessionLocal() as db:
        assert db.get(ScheduleSlot, slot).thumbnail_id == keep
        assert db.get(CourseAlias, alias).thumbnail_id == keep
        rec = db.get(UploadRecord, record)
        assert rec.thumbnail_id == keep
        assert rec.updated_at.date() == old.date()  # the statistics read it as the last LMS sync
        assert db.get(Thumbnail, gone) is None
        assert db.get(Thumbnail, keep).is_shared  # or the other teacher could not use it
    assert not gone_file.exists() and _file(keep).exists()
    assert keep in [t["id"] for t in client.get("/api/thumbnails", headers=b).json()["thumbnails"]]


def test_merge_of_one_teachers_private_covers_stays_private(client, make_user) -> None:
    admin, a = make_user(role="admin"), make_user()
    keep, gone = _upload(client, a, "a.png", "#414243"), _upload(client, a, "b.png", "#414243")
    assert client.post("/api/admin/covers/merge", headers=admin, json={"keep_id": keep, "remove_ids": [gone]}).status_code == 200
    assert _listed(client, admin)[keep]["is_shared"] is False


def test_merge_rejects_a_missing_cover_and_a_single_one(client, make_user) -> None:
    admin = make_user(role="admin")
    cover = _upload(client, admin, "a.png", "#515253")
    url = "/api/admin/covers/merge"
    assert client.post(url, headers=admin, json={"keep_id": cover, "remove_ids": [cover]}).status_code == 400
    assert client.post(url, headers=admin, json={"keep_id": cover, "remove_ids": [10**6]}).status_code == 404
    assert client.post(url, headers=admin, json={"keep_id": 10**6, "remove_ids": [cover]}).status_code == 404
    assert cover in _listed(client, admin)


def test_only_unused_covers_are_deleted_all_or_none(client, make_user) -> None:
    admin, a = make_user(role="admin"), make_user()
    used, free, recent = (_upload(client, a, f"{n}.png", c) for n, c in (("u", "#616263"), ("f", "#717273"), ("v", "#818283")))
    _add(_slot(a, used))
    _add(UploadRecord(user_id=_uid(a), folder_name="now", youtube_status="uploaded", thumbnail_id=recent))
    long_ago = datetime.now(timezone.utc) - timedelta(days=61)
    _add(UploadRecord(user_id=_uid(a), folder_name="old", youtube_status="uploaded", thumbnail_id=free, created_at=long_ago))
    url = "/api/admin/covers/delete"

    r = client.post(url, headers=admin, json={"ids": [used, free]})
    assert r.status_code == 409 and "u.png" in r.json()["detail"]
    assert client.post(url, headers=admin, json={"ids": [recent]}).status_code == 409
    assert free in _listed(client, admin)

    path = _file(free)
    assert client.post(url, headers=admin, json={"ids": [free]}).status_code == 200
    assert free not in _listed(client, admin) and not path.exists()
    assert client.post(url, headers=admin, json={"ids": [free]}).status_code == 404


def test_upload_starts_even_if_the_cover_was_deleted_meanwhile(client, make_user, monkeypatch) -> None:
    monkeypatch.setattr("app.api.uploads.get_valid_youtube_credentials", lambda *_: (object(), "shared"))
    monkeypatch.setattr("app.api.uploads.init_resumable_upload", lambda **_: "https://upload.example.test/1")
    admin, a = make_user(role="admin"), make_user()
    cover = _upload(client, a, "soon-gone.png", "#a1a2a3")
    body = {
        "folder_name": "x.mp4",
        "lesson_date_str": "14.12.2026 18:00",
        "course_name": "Python",
        "file_size_bytes": 10,
        "thumbnail_id": cover,
    }
    used = client.post("/api/uploads/init", headers=a, json=body)
    assert used.status_code == 200, used.text
    with SessionLocal() as db:
        record = db.get(UploadRecord, used.json()["record_id"])
        assert record.thumbnail_id == cover
        record.created_at = datetime.now(timezone.utc) - timedelta(days=61)
        db.commit()

    assert client.post("/api/admin/covers/delete", headers=admin, json={"ids": [cover]}).status_code == 200
    late = client.post("/api/uploads/init", headers=a, json=body)  # the page was opened before
    assert late.status_code == 200, late.text
    with SessionLocal() as db:
        assert db.get(UploadRecord, late.json()["record_id"]).thumbnail_id is None


def test_owner_cannot_take_away_a_cover_that_others_use(client, make_user) -> None:
    owner, other = make_user(), make_user()
    cover = _upload(client, owner, "shared.png", "#919293")
    share = f"/api/thumbnails/{cover}/share"
    assert client.patch(share, headers=owner, json={"is_shared": True}).status_code == 200
    _add(_slot(owner, cover))
    (slot,) = _add(_slot(other, cover))

    assert client.delete(f"/api/thumbnails/{cover}", headers=owner).status_code == 409
    assert client.patch(share, headers=owner, json={"is_shared": False}).status_code == 409

    with SessionLocal() as db:
        db.delete(db.get(ScheduleSlot, slot))
        db.commit()
    assert client.patch(share, headers=owner, json={"is_shared": False}).status_code == 200
    assert client.delete(f"/api/thumbnails/{cover}", headers=owner).status_code == 200  # own lessons do not block


def test_storage_counts_the_whole_folder_by_parts(client, make_user, monkeypatch, tmp_path) -> None:
    boss = make_user(role="superadmin")
    data, backups = tmp_path / "data", tmp_path / "backups"
    for path in (data / "users/1/thumbnails/a.png", data / "shared/x", backups / "pre/b.tar.gz", tmp_path / "log"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 50_000)
    monkeypatch.setattr(settings, "DATA_DIR", data)
    monkeypatch.setattr(settings, "BACKUP_DIR", backups)
    monkeypatch.setattr(settings, "STORAGE_ROOT", tmp_path)
    monkeypatch.setattr(settings, "STORAGE_LIMIT_MB", 1024)
    monkeypatch.setattr(storage_service, "_cached", None)

    assert client.get("/api/admin/storage", headers=make_user(role="admin")).status_code == 403
    body = client.get("/api/admin/storage", headers=boss).json()
    parts = body["parts"]
    assert parts["covers"] >= 50_000 and parts["backups"] >= 50_000 and parts["other"] >= 100_000
    assert parts["app"] == 0
    assert body["used_bytes"] == sum(parts.values())
    assert body["limit_bytes"] == 1024**3

    (tmp_path / "log2").write_bytes(b"x" * 50_000)
    assert client.get("/api/admin/storage", headers=boss).json()["used_bytes"] == body["used_bytes"]  # cached
    fresh = client.get("/api/admin/storage?refresh=true", headers=boss).json()
    assert fresh["used_bytes"] >= body["used_bytes"] + 50_000


def test_storage_without_a_limit(client, make_user, monkeypatch) -> None:
    monkeypatch.setattr(settings, "STORAGE_LIMIT_MB", 0)
    monkeypatch.setattr(storage_service, "_cached", None)
    assert client.get("/api/admin/storage", headers=make_user(role="superadmin")).json()["limit_bytes"] is None
