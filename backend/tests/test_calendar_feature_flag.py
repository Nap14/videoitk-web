from __future__ import annotations

import pytest

from app.services import google_calendar_service

CALENDAR_ENDPOINTS = [
    ("get", "/api/calendar/oauth/start", None),
    ("delete", "/api/calendar/disconnect", None),
    ("get", "/api/calendar/calendars", None),
    ("patch", "/api/calendar/settings", {"sync_enabled": True}),
    ("post", "/api/calendar/sync-preview", {"week_offset": 0, "use_ai": False}),
    ("post", "/api/calendar/sync-apply", {"items": []}),
    ("get", "/api/calendar/aliases", None),
    ("post", "/api/calendar/aliases", {"raw_title": "x", "course_name": "y"}),
    ("delete", "/api/calendar/aliases/1", None),
    ("put", "/api/calendar/admin-email", {"calendar_admin_email": "a@b.c"}),
    ("put", "/api/calendar/gemini-key", {"api_key": "AIza"}),
    ("delete", "/api/calendar/gemini-key", None),
]


@pytest.mark.parametrize("role", ["teacher", "admin"])
def test_calendar_is_hidden_from_everyone_but_the_superadmin(client, make_user, role) -> None:
    hdr = make_user(role=role)
    for method, url, body in CALENDAR_ENDPOINTS:
        kwargs = {"json": body} if body is not None else {}
        r = getattr(client, method)(url, headers=hdr, **kwargs)
        assert r.status_code == 403, (role, method, url, r.status_code)

    assert client.get("/api/calendar/status", headers=hdr).json()["feature_enabled"] is False
    assert client.get("/api/calendar/pending", headers=hdr).json() == {"pending": 0}
    me = client.get("/api/auth/me", headers=hdr).json()["user"]
    assert me["calendar"]["feature_enabled"] is False


def test_superadmin_sees_the_calendar(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    assert client.get("/api/calendar/status", headers=hdr).json()["feature_enabled"] is True
    assert client.get("/api/calendar/aliases", headers=hdr).status_code == 200


def test_school_calendar_settings_stay_admin_only_when_the_flag_opens(client, make_user, monkeypatch) -> None:
    monkeypatch.setattr(google_calendar_service, "calendar_feature_enabled", lambda user: True)
    monkeypatch.setattr("app.api.calendar.calendar_feature_enabled", lambda user: True)
    teacher = make_user(role="teacher")
    assert client.get("/api/calendar/aliases", headers=teacher).status_code == 200
    assert client.put("/api/calendar/gemini-key", headers=teacher, json={"api_key": "AIza"}).status_code == 403
    assert client.put("/api/calendar/admin-email", headers=teacher, json={"calendar_admin_email": "a@b.c"}).status_code == 403
