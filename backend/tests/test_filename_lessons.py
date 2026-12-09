"""Videos dropped loose into the Zoom folder and named by the teacher: '07.12.26 Blender Pro3.mp4'."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.services.schedule_matcher import hint_match_score, parse_recording_name

KYIV = ZoneInfo("Europe/Kyiv")


def _preview(client, hdr, *names: str):  # type: ignore[no-untyped-def]
    res = client.post(
        "/api/uploads/preview",
        headers=hdr,
        json={
            "recording_timezone": "Europe/Kyiv",
            "folders": [{"folder_name": n, "mp4_filename": n, "size_bytes": 1000} for n in names],
        },
    )
    assert res.status_code == 200, res.text
    return {it["folder_name"]: it for it in res.json()["items"]}


def _add_slot(client, hdr, day: str, start: str, course: str, **extra):  # type: ignore[no-untyped-def]
    body = {"day_of_week": day, "start_time": start, "input_timezone": "Europe/Kyiv", "course_name": course}
    body.update(extra)
    res = client.post("/api/schedule", headers=hdr, json=body)
    assert res.status_code == 200, res.text


def test_file_names_with_short_dates_are_parsed() -> None:
    r = parse_recording_name("07.12.26 Blender Pro3.mp4", "Europe/Kyiv")
    assert (r.rec_dt, r.rec_date, r.hint) == (None, date(2026, 12, 7), "Blender Pro3")
    glued = parse_recording_name("08.12.26Blender Pro2.mp4", "Europe/Kyiv")
    assert (glued.rec_date, glued.hint) == (date(2026, 12, 8), "Blender Pro2")
    timed = parse_recording_name("07.12.2026 18.30 Python.mp4", "Europe/Kyiv")
    assert timed.rec_dt == datetime(2026, 12, 7, 18, 30, tzinfo=KYIV)
    assert timed.hint == "Python"
    # Zoom's own folders keep working; their default topic is not a course hint
    zoom = parse_recording_name("2026-12-07 18.00.00 Teacher's Zoom Meeting", "Europe/Kyiv")
    assert zoom.rec_dt == datetime(2026, 12, 7, 18, 0, tzinfo=KYIV) and zoom.hint == ""
    pmr = parse_recording_name("2026-12-09 13.25.55 Teacher's Personal Meeting Room", "Europe/Kyiv")
    assert pmr.hint == ""
    assert parse_recording_name("video1360282743 3.mp4", "Europe/Kyiv").hint == ""
    # "1.0" after the date is a version, not a time; impossible dates are not dates
    assert parse_recording_name("07.12.26 Unity 1.0.mp4", "Europe/Kyiv").hint == "Unity 1.0"
    assert parse_recording_name("31.02.26 x.mp4", "Europe/Kyiv").rec_date is None
    assert parse_recording_name("video1234.mp4", "Europe/Kyiv").rec_date is None


def test_hint_score_handles_glued_words_and_numbers() -> None:
    assert hint_match_score("Unity Pro", "UnityPro/пн-ср/Ващишин") == 1.0
    assert hint_match_score("Blender Pro3", "Blender Pro 3") == 1.0
    assert 0.6 < hint_match_score("Blender Pro3", "Blender Pro/Ващишин") < 1.0
    # a lone digit must not be "found" inside another number
    assert hint_match_score("Unity 3", "Unity 13") == 0.5


def test_dated_file_takes_time_of_matching_lesson_that_day(client, make_user) -> None:
    hdr = make_user()
    _add_slot(client, hdr, "Monday", "17:00", "Python Start/Ващишин")
    _add_slot(client, hdr, "Monday", "18:00", "Blender Pro/Ващишин", lms_course_id="555")
    items = _preview(client, hdr, "07.12.26 Blender Pro3.mp4")  # Monday
    it = items["07.12.26 Blender Pro3.mp4"]
    assert it["status"] == "ready"
    assert it["match_source"] == "schedule"
    assert it["course_name"] == "Blender Pro/Ващишин"
    assert it["lesson_date_str"] == "07.12.2026 18:00"
    assert it["lms_course_id"] == "555"


def test_unknown_course_gets_date_and_suggestion(client, make_user) -> None:
    hdr = make_user()
    items = _preview(client, hdr, "07.12.26 Blender Pro3.mp4", "08.12.26 ILLY.mp4", "random.mp4")
    blender = items["07.12.26 Blender Pro3.mp4"]
    assert blender["status"] == "unmatched"
    assert blender["lesson_date_str"] == "07.12.2026"
    assert blender["lesson_day_of_week"] == "Monday"
    assert blender["has_time"] is False
    assert blender["course_hint"] == "Blender Pro3"
    assert blender["suggested_course"]["course_name"]
    assert items["random.mp4"]["lesson_date_str"] == "Невідома дата"
    assert items["random.mp4"]["suggested_course"] is None


def test_known_course_on_another_day_matched_by_name(client, make_user) -> None:
    hdr = make_user()
    _add_slot(client, hdr, "Friday", "18:00", "Unity Pro", lms_course_id="77")
    items = _preview(client, hdr, "08.12.26 Unity Pro.mp4")  # Tuesday, no slot that day
    it = items["08.12.26 Unity Pro.mp4"]
    assert it["status"] == "ready"
    assert it["match_source"] == "filename"
    assert it["youtube_title"] == "Unity Pro/08.12.2026"
    assert it["lms_course_id"] == "77"


def test_slot_added_from_file_remembers_the_file_name(client, make_user) -> None:
    hdr = make_user()
    # Teacher names the course differently from the file ("Bogdan" -> student surname)
    _add_slot(client, hdr, "Monday", "16:00", "Мельник/Blender/Ващишин", name_hint="Bogdan")
    items = _preview(client, hdr, "07.12.26 Bogdan.mp4", "14.12.26 Bogdan.mp4")
    for name in ("07.12.26 Bogdan.mp4", "14.12.26 Bogdan.mp4"):
        assert items[name]["status"] == "ready"
        assert items[name]["course_name"] == "Мельник/Blender/Ващишин"
        assert items[name]["lesson_date_str"].endswith("16:00")


def test_two_dated_files_of_same_lesson_become_parts(client, make_user) -> None:
    hdr = make_user()
    _add_slot(client, hdr, "Friday", "18:00", "Roblox")
    items = _preview(client, hdr, "11.12.26 Roblox Ч1.mp4", "11.12.26 Roblox Ч2.mp4", "11.12.26 Roblox (2).mp4")
    suffixes = sorted(it["part_suffix"] for it in items.values())
    assert suffixes == [" Ч1", " Ч2", " Ч3"]
    assert parse_recording_name("11.12.26 Roblox (2).mp4", "Europe/Kyiv").hint == "Roblox"
    # a course number is kept: "Blender Pro2" and "Blender Pro3" are different courses
    assert parse_recording_name("08.12.26 Blender Pro2.mp4", "Europe/Kyiv").hint == "Blender Pro2"


def test_upload_without_lesson_date_is_refused(client, make_user) -> None:
    hdr = make_user()
    res = client.post(
        "/api/uploads/init",
        headers=hdr,
        json={"folder_name": "video1.mp4", "lesson_date_str": "Невідома дата", "course_name": "Blender", "file_size_bytes": 10},
    )
    assert res.status_code == 400
    assert "дату" in res.json()["detail"]


def test_version_numbers_are_not_dates() -> None:
    assert parse_recording_name("1.10.2 Unity.mp4", "Europe/Kyiv").rec_date is None


def test_reused_file_name_with_another_file_is_a_new_recording(client, make_user) -> None:
    from app.core.database import SessionLocal
    from app.models.entities import UploadRecord, User
    from app.services.schedule_matcher import file_fingerprint

    hdr = make_user()
    me = client.get("/api/auth/me", headers=hdr).json()["user"]
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == me["email"]).first()
        db.add(UploadRecord(
            user_id=user.id, folder_name="Blender.mp4", lesson_date_str="02.12.2026", course_name="Blender",
            youtube_status="uploaded", youtube_url="https://youtu.be/AAAAAAAAAAA",
            file_size_bytes=1000, file_fingerprint=file_fingerprint(1000, 111),
        ))
        db.add(UploadRecord(
            user_id=user.id, folder_name="old.mp4", lesson_date_str="02.12.2026", course_name="Blender",
            youtube_status="uploaded", youtube_url="https://youtu.be/BBBBBBBBBBB",
        ))
        db.commit()

    def preview(name: str, size: int, mtime: int):  # type: ignore[no-untyped-def]
        res = client.post("/api/uploads/preview", headers=hdr, json={
            "recording_timezone": "Europe/Kyiv",
            "folders": [{"folder_name": name, "mp4_filename": name, "size_bytes": size, "file_mtime_ms": mtime}],
        })
        return res.json()["items"][0]

    assert preview("Blender.mp4", 1000, 111)["status"] == "already_uploaded"  # the same file
    assert preview("Blender.mp4", 2000, 222)["already_youtube_url"] is None  # next week's video
    assert preview("Blender.mp4", 1000, 999)["already_youtube_url"] is None  # same size, other file
    # uploads from before this change (no size stored) still count as done
    assert preview("old.mp4", 5, 5)["status"] == "already_uploaded"
