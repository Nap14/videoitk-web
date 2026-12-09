from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from googleapiclient.errors import HttpError

from app.core.database import SessionLocal
from app.models.entities import ScheduleSlot, User
from app.services import google_calendar_service
from app.services.google_calendar_service import calendar_series_end_reason

WEEK_START = datetime(2026, 12, 7, tzinfo=ZoneInfo("Europe/Kyiv"))


def _http_error(status: int) -> HttpError:
    return HttpError(SimpleNamespace(status=status, reason="x"), b"{}")


class _Req:
    def __init__(self, result):  # type: ignore[no-untyped-def]
        self.result = result

    def execute(self):  # type: ignore[no-untyped-def]
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class _FakeCalendar:
    """events().get / events().instances answering from dicts keyed by calendarId."""

    def __init__(self, events_by_cal, instances=None):  # type: ignore[no-untyped-def]
        self.events_by_cal = events_by_cal
        self.instances_result = instances if instances is not None else {"items": []}

    def events(self):  # type: ignore[no-untyped-def]
        return self

    def get(self, calendarId, eventId):  # type: ignore[no-untyped-def]
        return _Req(self.events_by_cal.get(calendarId, _http_error(404)))

    def instances(self, **kwargs):  # type: ignore[no-untyped-def]
        return _Req(self.instances_result)


def _reason(monkeypatch, fake: _FakeCalendar, cal: str = "school") -> str | None:
    monkeypatch.setattr(google_calendar_service, "build", lambda *a, **k: fake)
    return calendar_series_end_reason(object(), cal, "ser1", WEEK_START)  # type: ignore[arg-type]


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


RECURRING = {"id": "ser1", "status": "confirmed", "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO"]}


def test_series_with_future_occurrences_is_kept(monkeypatch) -> None:
    # Missing from this week only (holiday / one-off cancel) -> still has occurrences -> keep the slot
    fake = _FakeCalendar({"school": RECURRING}, instances={"items": [{"id": "ser1_x"}]})
    assert _reason(monkeypatch, fake) is None


def test_series_without_remaining_occurrences_has_ended(monkeypatch) -> None:
    assert "закінчилася" in (_reason(monkeypatch, _FakeCalendar({"school": RECURRING})) or "")


def test_cancelled_and_deleted_events(monkeypatch) -> None:
    assert "скасовано" in (_reason(monkeypatch, _FakeCalendar({"school": {**RECURRING, "status": "cancelled"}})) or "")
    assert "видалено" in (_reason(monkeypatch, _FakeCalendar({})) or "")


def test_event_found_in_primary_after_calendar_switch_is_not_deleted(monkeypatch) -> None:
    fake = _FakeCalendar({"primary": RECURRING}, instances={"items": [{"id": "ser1_x"}]})
    assert _reason(monkeypatch, fake, cal="other_calendar") is None


def test_api_errors_never_propose_deletion(monkeypatch) -> None:
    assert _reason(monkeypatch, _FakeCalendar({"school": _http_error(500)})) is None
    assert _reason(monkeypatch, _FakeCalendar({"school": RECURRING}, instances=_http_error(403))) is None


def test_single_event_past_vs_future(monkeypatch) -> None:
    past = {"id": "ser1", "status": "confirmed", "end": {"dateTime": _iso(WEEK_START - timedelta(days=3))}}
    future = {"id": "ser1", "status": "confirmed", "end": {"dateTime": _iso(WEEK_START + timedelta(days=2))}}
    assert "минула" in (_reason(monkeypatch, _FakeCalendar({"school": past})) or "")
    assert _reason(monkeypatch, _FakeCalendar({"school": future})) is None


def test_preview_proposes_and_apply_deletes_only_ended_synced_slots(client, make_user, monkeypatch) -> None:
    hdr = make_user(role="superadmin", timezone="Europe/Kyiv")
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == hdr["X-Test-Email"]).first()
        u.google_calendar_id = "school"
        for day, hh, name, series in [
            ("Monday", 18, "Ended/GameSpace/Т", "ser_ended"),
            ("Tuesday", 18, "Alive/Python/Т", "ser_alive_not_this_week"),
            ("Wednesday", 18, "Manual/Slot/Т", None),  # never synced -> never proposed
        ]:
            db.add(
                ScheduleSlot(
                    user_id=u.id, day_of_week=day, start_time=time(hh, 0), timezone="Europe/Kyiv",
                    duration_minutes=50, course_name=name, lms_course_id="", color="#3b82f6",
                    external_event_series_id=series,
                )
            )
        db.commit()
        manual_id = db.query(ScheduleSlot).filter(ScheduleSlot.course_name == "Manual/Slot/Т").one().id
        uid = u.id

    monkeypatch.setattr(google_calendar_service, "get_valid_calendar_credentials", lambda user: object())
    monkeypatch.setattr("app.api.calendar.get_valid_calendar_credentials", lambda user: object())
    monkeypatch.setattr(google_calendar_service, "fetch_calendar_events", lambda **kw: [])
    monkeypatch.setattr(
        google_calendar_service,
        "calendar_series_end_reason",
        lambda creds, cal, sid, from_dt: "Серія подій у Google Calendar закінчилася" if sid == "ser_ended" else None,
    )

    prev = client.post("/api/calendar/sync-preview", headers=hdr, json={"week_offset": 0, "use_ai": False}).json()
    assert [s["course_name"] for s in prev["removed_slots"]] == ["Ended/GameSpace/Т"]
    assert client.get("/api/calendar/pending", headers=hdr).json() == {"pending": 1}

    ended_id = prev["removed_slots"][0]["slot_id"]
    # A forged request cannot delete a manual (never synced) slot
    r = client.post(
        "/api/calendar/sync-apply",
        headers=hdr,
        json={"items": [], "delete_slot_ids": [ended_id, manual_id]},
    )
    assert r.status_code == 200 and r.json()["slots_deleted"] == 1
    with SessionLocal() as db:
        left = sorted(s.course_name for s in db.query(ScheduleSlot).filter(ScheduleSlot.user_id == uid).all())
    assert left == ["Alive/Python/Т", "Manual/Slot/Т"]
    assert client.get("/api/calendar/pending", headers=hdr).json() == {"pending": 0}

    # The old "wipe the whole schedule" flag is gone: an old/forged request must not delete anything
    r = client.post("/api/calendar/sync-apply", headers=hdr, json={"items": [], "replace_entire_schedule": True})
    assert r.status_code == 200 and r.json()["slots_deleted"] == 0
    with SessionLocal() as db:
        assert db.query(ScheduleSlot).filter(ScheduleSlot.user_id == uid).count() == 2

