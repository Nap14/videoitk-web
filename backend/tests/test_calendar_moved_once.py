from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.database import SessionLocal
from app.models.entities import ScheduleSlot, User
from app.services import google_calendar_service

KYIV = ZoneInfo("Europe/Kyiv")


def _monday() -> datetime:
    now = datetime.now(KYIV)
    d = (now - timedelta(days=now.weekday())).date()
    return datetime(d.year, d.month, d.day, tzinfo=KYIV)


def _ev(series: str, title: str, start: datetime, original: datetime | None = None) -> dict:
    moved = original is not None and original != start
    return {
        "event_id": f"{series}_{start:%Y%m%d}",
        "series_id": series,
        "is_recurring": True,
        "summary": title,
        "alias_key": title.lower(),
        "start_dt": start,
        "end_dt": start + timedelta(minutes=50),
        "original_start_dt": original if moved else start,
        "is_moved_once": moved,
        "duration_minutes": 50,
        "creator_email": "school-admin@example.com",
        "organizer_email": "school-admin@example.com",
        "color_id": "",
    }


def _slot(uid: int, day: str, hh: int, name: str, series: str) -> ScheduleSlot:
    return ScheduleSlot(
        user_id=uid, day_of_week=day, start_time=time(hh, 0), timezone="Europe/Kyiv", duration_minutes=50,
        course_name=name, lms_course_id="", color="#3b82f6", external_event_series_id=series,
    )


def _setup(make_user, monkeypatch, events, slots_spec, regular_times):  # type: ignore[no-untyped-def]
    hdr = make_user(role="superadmin", timezone="Europe/Kyiv")
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == hdr["X-Test-Email"]).first()
        u.google_calendar_id = "school"
        for spec in slots_spec:
            db.add(_slot(u.id, *spec))
        db.commit()
        uid = u.id
    monkeypatch.setattr(google_calendar_service, "get_valid_calendar_credentials", lambda user: object())
    monkeypatch.setattr("app.api.calendar.get_valid_calendar_credentials", lambda user: object())
    monkeypatch.setattr(google_calendar_service, "fetch_calendar_events", lambda **kw: events)
    monkeypatch.setattr(google_calendar_service, "calendar_series_end_reason", lambda *a: None)
    monkeypatch.setattr(
        google_calendar_service, "calendar_series_regular_times", lambda creds, cal, sid, from_dt, tz: regular_times[sid]
    )
    return hdr, uid


def test_one_off_move_is_not_a_weekly_slot_and_its_stray_slot_is_offered_for_deletion(
    client, make_user, monkeypatch
) -> None:
    mon = _monday()
    thu_18 = mon + timedelta(days=3, hours=18)
    wed_17 = mon + timedelta(days=2, hours=17)
    events = [_ev("ser_mb", "інд. Мазуренко Матвій Blender", wed_17, original=thu_18)]
    # Thursday is the real slot; Wednesday 17:00 was wrongly created from the one-off move earlier
    hdr, uid = _setup(
        make_user, monkeypatch, events,
        [("Thursday", 18, "Мазуренко/Blender/Т", "ser_mb"), ("Wednesday", 17, "Мазуренко/Blender/Т", "ser_mb")],
        {"ser_mb": {("Thursday", "18:00")}},
    )

    prev = client.post("/api/calendar/sync-preview", headers=hdr, json={"week_offset": 0, "use_ai": False}).json()
    (item,) = prev["items"]
    assert item["is_moved_once"] is True and item["action"] == "moved_once"
    assert (item["original_school_day_of_week"], item["original_school_start_time"]) == ("Thursday", "18:00")
    assert item["unchanged"] is True  # the regular Thursday slot exists -> nothing to do
    assert [(s["school_day_of_week"], s["school_start_time"]) for s in prev["removed_slots"]] == [("Wednesday", "17:00")]
    assert "Чт 18:00" in prev["removed_slots"][0]["reason"]
    assert client.get("/api/calendar/pending", headers=hdr).json() == {"pending": 1}

    # Even if a client sends the moved row with include_in_schedule=True, no weekly slot is created
    r = client.post(
        "/api/calendar/sync-apply",
        headers=hdr,
        json={
            "items": [{**item, "include_in_schedule": True}],
            "delete_slot_ids": [prev["removed_slots"][0]["slot_id"]],
        },
    )
    assert r.status_code == 200 and r.json()["slots_created"] == 0 and r.json()["slots_deleted"] == 1
    with SessionLocal() as db:
        left = [(s.day_of_week, s.start_time.strftime("%H:%M")) for s in db.query(ScheduleSlot).filter_by(user_id=uid)]
    assert left == [("Thursday", "18:00")]


def test_moved_lesson_landing_on_another_moved_lessons_time_does_not_replace_it(
    client, make_user, monkeypatch
) -> None:
    mon = _monday()
    tue_18 = mon + timedelta(days=1, hours=18)
    thu_18 = mon + timedelta(days=3, hours=18)
    fri_18 = mon + timedelta(days=4, hours=18)
    # A (regular Thu 18) moved to Tue 18, which is B's regular time; B moved to Fri 18 this week
    events = [
        _ev("ser_a", "інд. Альфа Python", tue_18, original=thu_18),
        _ev("ser_b", "інд. Бета Blender", fri_18, original=tue_18),
    ]
    hdr, uid = _setup(
        make_user, monkeypatch, events,
        [("Thursday", 18, "Альфа/Python/Т", "ser_a"), ("Tuesday", 18, "Бета/Blender/Т", "ser_b")],
        {"ser_a": {("Thursday", "18:00")}, "ser_b": {("Tuesday", "18:00")}},
    )

    prev = client.post("/api/calendar/sync-preview", headers=hdr, json={"week_offset": 0, "use_ai": False}).json()
    by_title = {i["raw_title"]: i for i in prev["items"]}
    a = by_title["інд. Альфа Python"]
    assert a["action"] == "moved_once" and a["conflict_course_name"] is None
    assert all(i["unchanged"] for i in prev["items"])
    assert prev["removed_slots"] == []  # both regular slots are kept

    r = client.post(
        "/api/calendar/sync-apply",
        headers=hdr,
        json={"items": [{**i, "include_in_schedule": True} for i in prev["items"]]},
    )
    assert r.status_code == 200 and r.json()["slots_created"] == 0 and r.json()["slots_updated"] == 0
    with SessionLocal() as db:
        slots = {(s.day_of_week, s.start_time.strftime("%H:%M")): s.course_name for s in db.query(ScheduleSlot).filter_by(user_id=uid)}
    assert slots == {("Thursday", "18:00"): "Альфа/Python/Т", ("Tuesday", "18:00"): "Бета/Blender/Т"}


def test_fetch_marks_moved_instances(monkeypatch) -> None:
    start = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
    orig = datetime(2026, 12, 10, 16, 0, tzinfo=timezone.utc)

    class _Svc:
        def events(self):  # type: ignore[no-untyped-def]
            return self

        def list(self, **kw):  # type: ignore[no-untyped-def]
            return self

        def execute(self):  # type: ignore[no-untyped-def]
            def item(i, s, o):  # type: ignore[no-untyped-def]
                return {
                    "id": f"ser_{i}", "recurringEventId": "ser", "summary": "Урок", "status": "confirmed",
                    "start": {"dateTime": s.isoformat()}, "end": {"dateTime": (s + timedelta(minutes=50)).isoformat()},
                    "originalStartTime": {"dateTime": o.isoformat()},
                }
            return {"items": [item(1, start, orig), item(2, orig + timedelta(days=7), orig + timedelta(days=7))]}

    monkeypatch.setattr(google_calendar_service, "build", lambda *a, **k: _Svc())
    evs = google_calendar_service.fetch_calendar_events(object(), "cal", start, start + timedelta(days=14))  # type: ignore[arg-type]
    assert [e["is_moved_once"] for e in evs] == [True, False]
    assert evs[0]["original_start_dt"] == orig
