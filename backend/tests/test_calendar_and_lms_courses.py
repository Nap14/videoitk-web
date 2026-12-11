from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.core.database import SessionLocal
from app.models.entities import SchoolSettings, User
from app.services import google_calendar_service, lms_service
from app.services.calendar_parser import (
    extract_teacher_surname,
    parse_calendar_event_heuristic,
)
from app.services.google_calendar_service import get_gemini_api_key


@pytest.mark.parametrize(
    "raw_title,days,expected_course",
    [
        ("інд.Коваленко Марк Game Space", ["Monday"], "Коваленко/GameSpace/Шевченко"),
        ("інд.Тарас Мельник Blender", ["Tuesday", "Thursday"], "Мельник/Blender/Шевченко"),
        ("інд. Бондаренко Олексій JavaScript", ["Monday"], "Бондаренко/JS/Шевченко"),
        ("інд. Ткаченко Роман Web Pro", ["Tuesday"], "Ткаченко/WebPro/Шевченко"),
        ("Roblox Studio 1.0", ["Monday", "Wednesday"], "Roblox/пн-ср/Шевченко"),
        ("Unity Pro", ["Monday", "Wednesday"], "UnityPro/пн-ср/Шевченко"),
        ("Python Pro", ["Saturday"], "Python Pro/Шевченко"),
        ("Unity-C#", ["Saturday"], "Unity-C#/Шевченко"),
    ],
)
def test_school_calendar_heuristic_parser(raw_title: str, days: list[str], expected_course: str) -> None:
    thumbs = [
        {"id": 1, "name": "GS.png"},
        {"id": 2, "name": "blender.jpg"},
        {"id": 3, "name": "JS.jpg"},
        {"id": 4, "name": "webpro.jpg"},
        {"id": 5, "name": "roblox.jpg"},
        {"id": 6, "name": "unity.png"},
        {"id": 7, "name": "python.jpg"},
    ]
    lms_courses = [
        {"id": "10101", "name": "інд. Коваленко Марк Game Space (Шевченко)"},
        {"id": "10102", "name": "інд. Мельник Тарас Blender"},
        {"id": "10103", "name": "Roblox Studio 1.0 пн-ср Шевченко"},
        {"id": "10104", "name": "Python Pro Сб Шевченко"},
    ]
    res = parse_calendar_event_heuristic(
        raw_title=raw_title,
        days_of_week=days,
        teacher_surname="Шевченко",
        thumbnails=thumbs,
        lms_courses=lms_courses,
        creator_email="school-admin@example.com",
        school_admin_email="school-admin@example.com",
    )
    assert res["is_lesson"] is True
    assert res["course_name"] == expected_course
    assert res["thumbnail_id"] is not None
    if "Коваленко" in raw_title:
        assert res["lms_course_id"] == "10101"
    if "Мельник" in raw_title:
        assert res["lms_course_id"] == "10102"
    if "Roblox" in raw_title:
        assert res["lms_course_id"] == "10103"


def test_non_lesson_personal_events_detected() -> None:
    # 1. Generic non-lesson keywords when school_admin_email is not configured
    res = parse_calendar_event_heuristic(
        raw_title="Англійська розмовний клуб",
        days_of_week=["Thursday"],
        teacher_surname="Шевченко",
        creator_email="teacher@example.com",
    )
    assert res["is_lesson"] is False

    # 2. Private tutoring containing 'Blender' is marked non-lesson when school_admin_email is configured
    #    and creator_email is the teacher rather than school-admin@example.com
    res_private = parse_calendar_event_heuristic(
        raw_title="Олег Blender",
        days_of_week=["Monday"],
        teacher_surname="Шевченко",
        creator_email="teacher@example.com",
        school_admin_email="school-admin@example.com",
    )
    assert res_private["is_lesson"] is False

    res_school = parse_calendar_event_heuristic(
        raw_title="інд.Коваленко Марк Game Space",
        days_of_week=["Monday"],
        teacher_surname="Шевченко",
        creator_email="school-admin@example.com",
        school_admin_email="school-admin@example.com",
    )
    assert res_school["is_lesson"] is True


def test_extract_teacher_surname() -> None:
    assert extract_teacher_surname("Шевченко О.") == "Шевченко"
    assert extract_teacher_surname("Олена Шевченко") == "Шевченко"
    assert extract_teacher_surname("Іван", ["Коваленко/GameSpace/Петренко"]) == "Петренко"


def test_lms_courses_endpoint_parses_sendpulse_response(client, make_user, monkeypatch) -> None:
    hdr = make_user(role="admin")
    with SessionLocal() as db:
        ss = db.query(SchoolSettings).filter(SchoolSettings.id == 1).first()
        if not ss:
            db.add(SchoolSettings(id=1, lms_school_id="999"))
        else:
            ss.lms_school_id = "999"
        u = db.query(User).filter(User.email == hdr["X-Test-Email"]).first()
        u.lms_token = "valid-lms-token"
        db.commit()

    def fake_get(url: str, headers=None, timeout=12):  # type: ignore[no-untyped-def]
        assert "/courses/999" in url
        return SimpleNamespace(
            status_code=200,
            json=lambda: {
                "data": {
                    "total": 2,
                    "items": [
                        {"id": 10101, "name": "Коваленко GameSpace"},
                        {"id": 10103, "title": "Roblox пн-ср"},
                    ],
                }
            },
        )

    monkeypatch.setattr(lms_service.requests, "get", fake_get)
    r = client.get("/api/lms/courses", headers=hdr)
    assert r.status_code == 200
    courses = r.json()["courses"]
    assert courses == [
        {"id": "10101", "name": "Коваленко GameSpace", "status": ""},
        {"id": "10103", "name": "Roblox пн-ср", "status": ""},
    ]


def test_env_oauth_and_ui_gemini_key_and_school_admin_email(client, make_user, monkeypatch) -> None:
    teacher_hdr = make_user(role="teacher")
    admin_hdr = make_user(role="superadmin")  # calendar is behind the superadmin-only feature flag

    # Regular teacher cannot change school calendar admin email or Gemini key
    assert (
        client.put(
            "/api/calendar/admin-email",
            headers=teacher_hdr,
            json={"calendar_admin_email": "school-admin@example.com"},
        ).status_code
        == 403
    )
    assert (
        client.put("/api/calendar/gemini-key", headers=teacher_hdr, json={"api_key": "AIzaTest"}).status_code
        == 403
    )

    # Admin configures school calendar admin email
    r_email = client.put(
        "/api/calendar/admin-email",
        headers=admin_hdr,
        json={"calendar_admin_email": "School-Admin@example.com"},
    )
    assert r_email.status_code == 200
    assert r_email.json()["school_admin_email"] == "school-admin@example.com"

    # Google OAuth comes from .env; Gemini key can be set/replaced/deleted via Admin UI
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "env-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "env-client-secret")

    r_gem = client.put("/api/calendar/gemini-key", headers=admin_hdr, json={"api_key": "AIzaUiTestKey"})
    assert r_gem.status_code == 200
    assert r_gem.json()["has_gemini_key"] is True
    with SessionLocal() as db:
        ss = db.query(SchoolSettings).first()
        assert ss.gemini_api_key_encrypted and "AIzaUiTestKey" not in ss.gemini_api_key_encrypted
        assert get_gemini_api_key(db) == "AIzaUiTestKey"

    cal_st = client.get("/api/calendar/status", headers=admin_hdr).json()
    assert cal_st["has_client_secret"] is True
    assert cal_st["has_gemini_key"] is True
    assert cal_st["school_admin_email"] == "school-admin@example.com"

    r_del = client.delete("/api/calendar/gemini-key", headers=admin_hdr)
    assert r_del.status_code == 200
    assert r_del.json()["has_gemini_key"] is False


def test_calendar_sync_preview_apply_and_rescheduled_upload_matching(client, make_user, monkeypatch) -> None:
    hdr = make_user(role="superadmin", timezone="Europe/Kyiv")
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == hdr["X-Test-Email"]).first()
        u.name = "Шевченко О."
        u.google_calendar_sync_enabled = True
        u.google_calendar_id = "school_cal_id"
        u.google_calendar_name = "Шевченко О."
        db.commit()

    kyiv = ZoneInfo("Europe/Kyiv")
    now = datetime.now(kyiv)
    monday = (now - timedelta(days=now.weekday())).date()
    mon_18 = datetime(monday.year, monday.month, monday.day, 18, 0, tzinfo=kyiv)
    thu_15 = datetime(monday.year, monday.month, monday.day, 15, 0, tzinfo=kyiv) + timedelta(days=3)

    fake_week_events = [
        {
            "event_id": "ev1",
            "series_id": "ser_kovalenko",
            "is_recurring": True,
            "summary": "інд.Коваленко Марк Game Space",
            "alias_key": "інд.коваленко марк game space",
            "start_dt": mon_18,
            "end_dt": mon_18 + timedelta(minutes=50),
            "duration_minutes": 50,
            "creator_email": "school-admin@example.com",
            "organizer_email": "school-admin@example.com",
            "color_id": "4",
        },
        {
            "event_id": "ev2",
            "series_id": "ser_personal",
            "is_recurring": True,
            "summary": "Англійська розмовний клуб",
            "alias_key": "англійська розмовний клуб",
            "start_dt": thu_15,
            "end_dt": thu_15 + timedelta(minutes=50),
            "duration_minutes": 50,
            "creator_email": "teacher@example.com",
            "organizer_email": "teacher@example.com",
            "color_id": "1",
        },
    ]

    monkeypatch.setattr(google_calendar_service, "get_valid_calendar_credentials", lambda user: object())
    monkeypatch.setattr(
        google_calendar_service,
        "fetch_calendar_events",
        lambda creds, calendar_id, time_min, time_max: fake_week_events,
    )

    r_prev = client.post("/api/calendar/sync-preview", headers=hdr, json={"week_offset": 0, "use_ai": False})
    assert r_prev.status_code == 200, r_prev.text
    items = r_prev.json()["items"]
    assert len(items) == 2

    lesson_item = next(i for i in items if "Коваленко" in i["raw_title"])
    personal_item = next(i for i in items if "Англійська" in i["raw_title"])
    assert lesson_item["course_name"] == "Коваленко/GameSpace/Шевченко"
    assert lesson_item["is_ignored"] is False
    assert personal_item["is_ignored"] is True
    assert lesson_item["unchanged"] is False and personal_item["unchanged"] is False

    # Red badge on the Schedule page: both events are new
    monkeypatch.setattr("app.api.calendar.get_valid_calendar_credentials", lambda user: object())
    assert client.get("/api/calendar/pending", headers=hdr).json() == {"pending": 2}

    # Teacher sets LMS ID 10101 and applies sync -> saves both ScheduleSlot and CourseAliases
    lesson_item["lms_course_id"] = "10101"
    r_apply = client.post(
        "/api/calendar/sync-apply",
        headers=hdr,
        json={
            "items": [
                {**lesson_item, "include_in_schedule": True},
                {**personal_item, "include_in_schedule": False},
            ],
        },
    )
    assert r_apply.status_code == 200
    assert r_apply.json()["slots_created"] == 1
    assert r_apply.json()["aliases_saved"] == 2

    # Aliases endpoint lists both the lesson alias and the ignored personal alias
    r_aliases = client.get("/api/calendar/aliases", headers=hdr)
    assert r_aliases.status_code == 200
    assert len(r_aliases.json()["aliases"]) == 2

    # Same week again: both events would change nothing now, so the popup hides them by default
    again = client.post("/api/calendar/sync-preview", headers=hdr, json={"week_offset": 0, "use_ai": False}).json()
    assert {i["raw_title"]: i["unchanged"] for i in again["items"]} == {
        lesson_item["raw_title"]: True,
        personal_item["raw_title"]: True,
    }
    assert client.get("/api/calendar/pending", headers=hdr).json() == {"pending": 0}

    # Now simulate a ONE-OFF RESCHEDULED lesson on Friday 16:00 (not in weekly schedule_slots!)
    fri_date = monday + timedelta(days=4)
    fri_16 = datetime(fri_date.year, fri_date.month, fri_date.day, 16, 0, tzinfo=kyiv)
    rescheduled_events = [
        {
            "event_id": "ev_moved_fri",
            "series_id": "ser_kovalenko",
            "is_recurring": True,
            "summary": "інд.Коваленко Марк Game Space",
            "alias_key": "інд.коваленко марк game space",
            "start_dt": fri_16,
            "end_dt": fri_16 + timedelta(minutes=50),
            "duration_minutes": 50,
            "creator_email": "school-admin@example.com",
            "organizer_email": "school-admin@example.com",
            "color_id": "4",
        },
        {
            "event_id": "ev_ignored_thu",
            "series_id": "ser_personal",
            "is_recurring": True,
            "summary": "Англійська розмовний клуб",
            "alias_key": "англійська розмовний клуб",
            "start_dt": thu_15,
            "end_dt": thu_15 + timedelta(minutes=50),
            "duration_minutes": 50,
            "creator_email": "teacher@example.com",
            "organizer_email": "teacher@example.com",
            "color_id": "1",
        },
    ]
    monkeypatch.setattr(
        google_calendar_service,
        "fetch_calendar_events",
        lambda creds, calendar_id, time_min, time_max: rescheduled_events,
    )

    fri_folder = f"{fri_date.strftime('%Y-%m-%d')} 16.01.10 Zoom Meeting"
    thu_folder = f"{(monday + timedelta(days=3)).strftime('%Y-%m-%d')} 15.01.00 Zoom Meeting"
    r_upload_prev = client.post(
        "/api/uploads/preview",
        headers=hdr,
        json={
            "recording_timezone": "Europe/Kyiv",
            "folders": [
                {"folder_name": fri_folder, "mp4_filename": "video1.mp4", "size_bytes": 1024},
                {"folder_name": thu_folder, "mp4_filename": "video2.mp4", "size_bytes": 1024},
            ],
        },
    )
    assert r_upload_prev.status_code == 200
    prev_by_folder = {it["folder_name"]: it for it in r_upload_prev.json()["items"]}

    # Friday rescheduled lesson is matched automatically via Google Calendar + saved CourseAlias!
    fri_res = prev_by_folder[fri_folder]
    assert fri_res["status"] == "ready"
    assert fri_res["course_name"] == "Коваленко/GameSpace/Шевченко"
    assert fri_res["lms_course_id"] == "10101"
    assert fri_res["match_source"] == "calendar_rescheduled"

    # Ignored personal event is NOT matched!
    thu_res = prev_by_folder[thu_folder]
    assert thu_res["status"] == "unmatched"


def test_calendar_pending_is_zero_without_connected_calendar(client, make_user) -> None:
    hdr = make_user(role="teacher")
    assert client.get("/api/calendar/pending", headers=hdr).json() == {"pending": 0}
