"""Schedule storage & Zoom-folder matching across DST, midnight, travel and conflicts."""
from __future__ import annotations

from datetime import datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.services.schedule_matcher import find_slot_occurrence, match_datetime_to_slot

KYIV = ZoneInfo("Europe/Kyiv")


def _slot(day: str, hh: int, mm: int, dur: int = 50, tz: str = "Europe/Kyiv", sid: int = 1):  # type: ignore[no-untyped-def]
    return SimpleNamespace(id=sid, day_of_week=day, start_time=time(hh, mm), timezone=tz, duration_minutes=dur)


def test_lesson_matches_in_winter_and_summer_despite_dst() -> None:
    slot = _slot("Tuesday", 18, 0)
    winter = datetime(2026, 1, 13, 18, 2, tzinfo=KYIV)  # Tue, UTC+2
    summer = datetime(2026, 7, 14, 18, 2, tzinfo=KYIV)  # Tue, UTC+3
    assert match_datetime_to_slot(winter, [slot]) is slot
    assert match_datetime_to_slot(summer, [slot]) is slot
    # one hour off must NOT match (that was the old UTC bug)
    assert match_datetime_to_slot(datetime(2026, 7, 14, 17, 0, tzinfo=KYIV), [slot]) is None


def test_traveling_teacher_recording_in_other_timezone_matches_school_lesson() -> None:
    slot = _slot("Tuesday", 18, 0)
    # Teacher's laptop is in Istanbul (UTC+3 all year). 18:00 Kyiv in January = 19:00 Istanbul.
    rec = datetime(2026, 1, 13, 19, 1, tzinfo=ZoneInfo("Europe/Istanbul"))
    found = find_slot_occurrence(rec, [slot])
    assert found is not None
    assert found[1].strftime("%d.%m.%Y %H:%M") == "13.01.2026 18:00"  # dated in school time
    # In July Kyiv is also UTC+3 -> 18:00 Istanbul
    assert match_datetime_to_slot(datetime(2026, 7, 14, 18, 1, tzinfo=ZoneInfo("Europe/Istanbul")), [slot]) is slot


def test_lesson_crossing_midnight() -> None:
    slot = _slot("Monday", 23, 30, dur=50)
    assert match_datetime_to_slot(datetime(2026, 11, 10, 0, 10, tzinfo=KYIV), [slot]) is slot  # Tue 00:10
    assert match_datetime_to_slot(datetime(2026, 11, 9, 23, 26, tzinfo=KYIV), [slot]) is slot  # 4 min early
    # A recording starting a few minutes before a 00:00 lesson belongs to it (previous calendar day)
    midnight = _slot("Tuesday", 0, 0, sid=2)
    assert match_datetime_to_slot(datetime(2026, 11, 9, 23, 57, tzinfo=KYIV), [midnight]) is midnight


def test_back_to_back_lessons_window_is_cut_by_next_lesson() -> None:
    a = _slot("Monday", 18, 0, dur=50, sid=1)
    b = _slot("Monday", 19, 0, dur=50, sid=2)
    assert match_datetime_to_slot(datetime(2026, 11, 9, 18, 53, tzinfo=KYIV), [a, b]) is a
    assert match_datetime_to_slot(datetime(2026, 11, 9, 18, 56, tzinfo=KYIV), [a, b]) is b


def _slot_payload(**kw):  # type: ignore[no-untyped-def]
    base = {"day_of_week": "Monday", "start_time": "18:00", "input_timezone": "Europe/Kyiv", "course_name": "Python"}
    base.update(kw)
    return base


def test_slot_is_stored_in_school_time_and_displayed_in_teacher_timezone(client, make_user) -> None:
    hdr = make_user(timezone="Europe/Istanbul")
    # Teacher in Istanbul types 19:00 in their own view during winter-time weeks
    r = client.post("/api/schedule", headers=hdr, json=_slot_payload(start_time="19:00", input_timezone="Europe/Istanbul"))
    assert r.status_code == 200, r.text
    slot = r.json()["slot"]
    assert slot["source_timezone"] == "Europe/Kyiv"
    assert slot["source_day_of_week"] == "Monday"
    # Displayed back in Istanbul time
    listed = client.get("/api/schedule?tz=Europe/Istanbul", headers=hdr).json()
    assert listed["school_timezone"] == "Europe/Kyiv"
    assert listed["slots"][0]["start_time"] == "19:00"
    # The same lesson viewed in Kyiv
    assert client.get("/api/schedule?tz=Europe/Kyiv", headers=hdr).json()["slots"][0]["start_time"] == slot["source_start_time"]


def test_slot_conflict_requires_confirmation(client, make_user) -> None:
    hdr = make_user()
    assert client.post("/api/schedule", headers=hdr, json=_slot_payload(course_name="A")).status_code == 200
    dup = client.post("/api/schedule", headers=hdr, json=_slot_payload(course_name="B"))
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "slot_conflict"
    assert dup.json()["detail"]["conflict_course_name"] == "A"
    assert len(client.get("/api/schedule", headers=hdr).json()["slots"]) == 1

    ok = client.post("/api/schedule", headers=hdr, json=_slot_payload(course_name="B", overwrite=True))
    assert ok.status_code == 200
    slots = client.get("/api/schedule", headers=hdr).json()["slots"]
    assert [s["course_name"] for s in slots] == ["B"]

    # Moving another lesson onto an occupied time also asks first
    other = client.post("/api/schedule", headers=hdr, json=_slot_payload(start_time="20:00", course_name="C")).json()["slot"]
    move = client.put(f"/api/schedule/{other['id']}", headers=hdr, json=_slot_payload(course_name="C"))
    assert move.status_code == 409
    move_ok = client.put(f"/api/schedule/{other['id']}", headers=hdr, json=_slot_payload(course_name="C", overwrite=True))
    assert move_ok.status_code == 200
    assert [s["course_name"] for s in client.get("/api/schedule", headers=hdr).json()["slots"]] == ["C"]


def test_preview_uses_school_date_for_lms_and_title(client, make_user) -> None:
    hdr = make_user(timezone="America/New_York")
    # Lesson Tuesday 01:00 Kyiv == Monday 18:00 New York (winter)
    client.post("/api/schedule", headers=hdr, json=_slot_payload(day_of_week="Tuesday", start_time="01:00", course_name="Night"))
    items = client.post(
        "/api/uploads/preview",
        headers=hdr,
        json={
            "recording_timezone": "America/New_York",
            "folders": [{"folder_name": "2026-12-07 18.01.00 Zoom Meeting", "mp4_filename": "v.mp4", "size_bytes": 1}],
        },
    ).json()["items"]
    assert items[0]["status"] == "ready"
    assert items[0]["lesson_date_str"] == "08.12.2026 01:00"  # Ukrainian date, like the LMS lesson name
    assert items[0]["timezone_used"] == "Europe/Kyiv"
    assert items[0]["youtube_title"] == "Night/08.12.2026"


def test_schedule_export_import_roundtrip_in_school_time(client, make_user) -> None:
    hdr = make_user(timezone="Asia/Tokyo")
    client.post("/api/schedule", headers=hdr, json=_slot_payload(start_time="18:00", course_name="GS"))
    exported = client.get("/api/schedule/export", headers=hdr).json()
    assert exported == {"Monday": {"18:00": {"name": "GS", "thumbnail": "", "lms_course_id": "", "duration": 50, "color": "#3b82f6"}}}
