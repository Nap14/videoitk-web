"""When no LMS lesson has the date in its name, the teacher picks the lesson from the course list."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.database import SessionLocal
from app.models.entities import UploadRecord, User
from app.services import lms_service
from app.services.lms_service import get_school_settings

URL = "https://youtu.be/AAAAAAAAAAA"
SECTIONS = [
    {"name": "Модуль 1", "lessons": [{"id": 11, "name": "Заняття 1. Знайомство"}, {"id": 12, "name": "Заняття 2. Цикли"}]},
    {"name": "Модуль 2", "lessons": [{"id": 21, "name": "Заняття 3. Функції"}]},
]


@pytest.fixture()
def sendpulse(monkeypatch):
    state = SimpleNamespace(saved=[], auth_ok=True)

    def get(url, **_kw):
        if not state.auth_ok:
            return SimpleNamespace(status_code=401, json=lambda: {})
        if url.endswith("/content"):
            flat = [{"id": les["id"], "content": []} for sec in SECTIONS for les in sec["lessons"]]
            return SimpleNamespace(status_code=200, json=lambda: flat)
        return SimpleNamespace(status_code=200, json=lambda: SECTIONS)

    def put(url, json, **_kw):
        state.saved.append((url.rsplit("/", 1)[1], json))
        return SimpleNamespace(status_code=200, json=lambda: {})

    monkeypatch.setattr(lms_service.requests, "get", get)
    monkeypatch.setattr(lms_service.requests, "put", put)
    return state


def _record(hdr, token: str = "tok", **fields) -> int:
    with SessionLocal() as db:
        get_school_settings(db).lms_school_id = "1"
        user = db.query(User).filter(User.email == hdr["X-Test-Email"]).one()
        user.lms_token = token
        data = {
            "folder_name": "f", "course_name": "Python", "lesson_date_str": "16.12.2026 18:00",
            "youtube_status": "uploaded", "youtube_url": URL, "lms_course_id": "5",
            "lms_status": "failed", "lms_details": "Урок з датою '16.12.26' не знайдено в курсі 5", **fields,
        }
        rec = UploadRecord(user_id=user.id, **data)
        db.add(rec)
        db.commit()
        return rec.id


def test_lessons_of_the_course_come_in_order_with_sections(client, make_user, sendpulse) -> None:
    t = make_user()
    rec = _record(t)
    r = client.get(f"/api/lms/sync-record/{rec}/lessons", headers=t)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "course_id": "5",
        "lessons": [
            {"id": 11, "name": "Заняття 1. Знайомство", "section": "Модуль 1"},
            {"id": 12, "name": "Заняття 2. Цикли", "section": "Модуль 1"},
            {"id": 21, "name": "Заняття 3. Функції", "section": "Модуль 2"},
        ],
    }


def test_by_date_it_is_not_found_but_the_picked_lesson_gets_the_video(client, make_user, sendpulse) -> None:
    t = make_user()
    rec = _record(t)
    assert client.post(f"/api/lms/sync-record/{rec}", headers=t).json()["lms_status"] == "failed"
    assert sendpulse.saved == []

    r = client.post(f"/api/lms/sync-record/{rec}", headers=t, json={"lesson_id": 12})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["lms_status"], body["lms_lesson_name"]) == ("synced", "Заняття 2. Цикли")
    lesson, saved = sendpulse.saved[0]
    assert lesson == "12" and saved["content"][0]["element"]["data"]["button"]["link"]["url"] == URL


def test_a_lesson_of_another_course_is_refused(client, make_user, sendpulse) -> None:
    t = make_user()
    rec = _record(t)
    body = client.post(f"/api/lms/sync-record/{rec}", headers=t, json={"lesson_id": 999}).json()
    assert body["lms_status"] == "failed" and "Обраний урок не знайдено" in body["lms_details"]
    assert sendpulse.saved == []


def test_only_own_records_and_clear_errors(client, make_user, sendpulse) -> None:
    t, other = make_user(), make_user()
    rec = _record(t)
    assert client.get(f"/api/lms/sync-record/{rec}/lessons", headers=other).status_code == 404
    assert client.post(f"/api/lms/sync-record/{rec}", headers=other, json={"lesson_id": 11}).status_code == 404
    assert client.get(f"/api/lms/sync-record/{rec}/lessons").status_code == 401

    no_course = _record(t, lms_course_id="")
    assert "курс LMS" in client.get(f"/api/lms/sync-record/{no_course}/lessons", headers=t).json()["detail"]
    tokenless = make_user()
    no_token = _record(tokenless, token="")
    assert "токен" in client.get(f"/api/lms/sync-record/{no_token}/lessons", headers=tokenless).json()["detail"]
    sendpulse.auth_ok = False
    r = client.get(f"/api/lms/sync-record/{rec}/lessons", headers=t)
    assert r.status_code == 400 and "стух" in r.json()["detail"]
