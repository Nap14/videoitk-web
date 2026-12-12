from __future__ import annotations

from datetime import date, time
from typing import Any, Dict, List

import pytest
from gradebook_fixtures import COL_02_12, COL_07_12, build_sheet

from app.core.database import SessionLocal
from app.models.entities import ScheduleSlot, UploadRecord, User
from app.services import google_sheets_service as gs
from app.services.google_calendar_service import apply_calendar_sync
from app.services.schedule_matcher import import_schedule_json

GRADEBOOK_ENDPOINTS = [
    ("get", "/api/gradebook/oauth/start", None),
    ("delete", "/api/gradebook/disconnect", None),
    ("put", "/api/gradebook/spreadsheet", {"spreadsheet_url_or_id": "x" * 30}),
    ("get", "/api/gradebook/tabs", None),
    ("put", "/api/gradebook/course-tab", {"course_name": "Unity", "sheet_tab": "Unity"}),
    ("get", "/api/gradebook/lesson-view?course_name=Unity", None),
    ("post", "/api/gradebook/tabs/update", {"sheet_tab": "Unity"}),
    ("post", "/api/gradebook/autofill-preview", {"sheet_tab": "Unity"}),
    ("post", "/api/gradebook/ignore-date", {"sheet_tab": "Unity", "lesson_key": "2026-12-02"}),
    ("delete", "/api/gradebook/ignore-date?sheet_tab=Unity&lesson_key=2026-12-02", None),
]

TAB = "Unity Pro пн+ср 20:00"


def _email(hdr: Dict[str, str]) -> str:
    return hdr["X-Test-Email"]


def _connect(hdr: Dict[str, str], course: str = "UnityPro", tab: str = TAB) -> None:
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        u.google_sheets_id = "sheet-id-" + "x" * 20
        db.add(ScheduleSlot(user_id=u.id, day_of_week="Monday", start_time=time(20, 0), course_name=course, gradebook_sheet_tab=tab))
        db.add(ScheduleSlot(user_id=u.id, day_of_week="Wednesday", start_time=time(20, 0), course_name=course))
        db.commit()


@pytest.fixture
def fake_sheets(monkeypatch):  # type: ignore[no-untyped-def]
    """Google is replaced by the fixture tab; batchUpdate bodies are recorded."""
    sent: List[Dict[str, Any]] = []

    class _Exec:
        def __init__(self, result: Any):
            self.result = result

        def execute(self) -> Any:
            return self.result

    class _Sheets:
        def get(self, spreadsheetId: str, **kw: Any) -> _Exec:  # noqa: N803
            if kw.get("includeGridData"):
                return _Exec({"sheets": [build_sheet()]})
            return _Exec({"properties": {"title": "Журнал"}, "sheets": [
                {"properties": {"sheetId": 1, "title": "Навігація", "index": 0}},
                {"properties": {"sheetId": 77, "title": TAB, "index": 1}},
            ]})

        def batchUpdate(self, spreadsheetId: str, body: Dict[str, Any]) -> _Exec:  # noqa: N802, N803
            sent.append(body)
            return _Exec({})

    class _Service:
        def spreadsheets(self) -> _Sheets:
            return _Sheets()

    monkeypatch.setattr(gs, "_sheets_service", lambda creds: _Service())
    monkeypatch.setattr(gs, "get_valid_sheets_credentials", lambda user: object())
    monkeypatch.setattr("app.api.gradebook.get_valid_sheets_credentials", lambda user: object())
    monkeypatch.setattr(gs, "today_school", lambda: date(2026, 12, 11))
    monkeypatch.setattr("app.api.gradebook.today_school", lambda: date(2026, 12, 11))
    monkeypatch.setattr("app.api.gradebook.resolve_topics_for_dates", lambda *a, **k: {"2026-12-02": "Робота зі скриптами"})
    gs._cache.clear()
    yield sent
    gs._cache.clear()


@pytest.mark.parametrize("role", ["teacher", "admin"])
def test_gradebook_is_hidden_from_everyone_but_the_superadmin(client, make_user, role) -> None:
    hdr = make_user(role=role)
    for method, url, body in GRADEBOOK_ENDPOINTS:
        kwargs = {"json": body} if body is not None else {}
        r = getattr(client, method)(url, headers=hdr, **kwargs)
        assert r.status_code == 403, (role, method, url, r.status_code)

    st = client.get("/api/gradebook/status", headers=hdr).json()
    assert st == {"feature_enabled": False, "autofill_enabled": False, "connected": False}
    assert client.get("/api/gradebook/reminders", headers=hdr).json() == {"total_debts": 0, "by_course": {}, "items": []}
    me = client.get("/api/auth/me", headers=hdr).json()["user"]
    assert me["gradebook"]["feature_enabled"] is False


def test_superadmin_sees_the_gradebook(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    st = client.get("/api/gradebook/status", headers=hdr).json()
    assert st["feature_enabled"] is True and st["autofill_enabled"] is True and st["connected"] is False
    assert st["redirect_uri_hint"].endswith("/api/gradebook/oauth/callback")
    # Not connected yet: a clear 400, not a crash
    assert client.get("/api/gradebook/tabs", headers=hdr).status_code == 400


def test_autofill_is_opened_separately_from_the_gradebook(client, make_user, grant_feature, fake_sheets) -> None:
    body = {"sheet_tab": TAB, "lesson_dates": ["2026-12-02"]}
    for role in ("teacher", "admin"):
        hdr = make_user(role=role)
        grant_feature(hdr, "gradebook")
        _connect(hdr)
        assert client.get("/api/gradebook/status", headers=hdr).json()["autofill_enabled"] is False
        assert client.get("/api/gradebook/lesson-view?course_name=UnityPro", headers=hdr).status_code == 200
        assert client.post("/api/gradebook/autofill-preview", headers=hdr, json=body).status_code == 403

    sa = make_user(role="superadmin")
    _connect(sa)
    r = client.post("/api/gradebook/autofill-preview", headers=sa, json={**body, "fill_topics": True})
    assert r.status_code == 200, r.text
    data = r.json()
    assert [(p["row_idx"], p["class_grade"]) for p in data["cell_proposals"]] == [(5, 5)]
    assert data["topic_proposals"][0]["topic"] == "Робота зі скриптами"
    assert fake_sheets == []  # a preview never writes


def test_lesson_view_focus_debts_and_topic_suggestions(client, make_user, fake_sheets) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)
    r = client.get("/api/gradebook/lesson-view?course_name=UnityPro&target_date=2026-12-03", headers=hdr)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["tab_bound"] is True and v["sheet_tab"] == TAB
    assert [lc["date_label"] for lc in v["tab"]["lessons"]] == ["30.11", "02.12", "07.12"]
    assert v["focus_index"] == 1  # the nearest past lesson
    assert v["topic_suggestions"] == {"2026-12-02": "Робота зі скриптами"}
    assert {d["date_label"] for d in v["debts"]} == {"02.12", "07.12"}
    assert [t["title"] for t in v["tabs"]] == [TAB]  # "Навігація" is a service tab

    rem = client.get("/api/gradebook/reminders", headers=hdr).json()
    assert rem["total_debts"] == 2 and rem["by_course"] == {"UnityPro": 2}

    assert client.post("/api/gradebook/ignore-date", headers=hdr, json={"sheet_tab": TAB, "lesson_key": "2026-12-07"}).json() == {
        "ignored_dates": ["2026-12-07"]
    }
    assert client.get("/api/gradebook/reminders", headers=hdr).json()["total_debts"] == 1
    client.delete("/api/gradebook/ignore-date", params={"sheet_tab": TAB, "lesson_key": "2026-12-07"}, headers=hdr)
    assert client.get("/api/gradebook/reminders", headers=hdr).json()["total_debts"] == 2


def test_unbound_course_gets_a_suggestion_and_binding_updates_every_slot(client, make_user, fake_sheets) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr, course="UnityPro", tab="")
    v = client.get("/api/gradebook/lesson-view?course_name=UnityPro", headers=hdr).json()
    assert v["tab_bound"] is False and v["suggested_tab"] == TAB

    r = client.put("/api/gradebook/course-tab", headers=hdr, json={"course_name": "UnityPro", "sheet_tab": TAB})
    assert r.json()["slots_updated"] == 2
    assert client.put("/api/gradebook/course-tab", headers=hdr, json={"course_name": "UnityPro", "sheet_tab": "Нема"}).status_code == 400
    slots = client.get("/api/schedule", headers=hdr).json()["slots"]
    assert {s["gradebook_sheet_tab"] for s in slots} == {TAB}


def test_save_sends_only_what_changed(client, make_user, fake_sheets) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)
    r = client.post(
        "/api/gradebook/tabs/update",
        headers=hdr,
        json={
            "sheet_tab": TAB,
            "topic_updates": [{"class_col": COL_02_12, "date_label": "02.12", "topic": "Тема"}],
            "cell_updates": [
                {"row_idx": 5, "class_col": COL_02_12, "date_label": "02.12", "student_name": "Іваненко Петро", "class_grade": 4},
                {"row_idx": 6, "class_col": COL_02_12, "date_label": "02.12", "student_name": "Петренко Анна", "extra_grade": None},
            ],
        },
    )
    assert r.status_code == 200, r.text
    reqs = fake_sheets[0]["requests"]
    assert [x["updateCells"]["fields"] for x in reqs] == ["userEnteredValue"] * 3
    assert all(x["updateCells"]["start"]["columnIndex"] >= 3 for x in reqs)

    bad = client.post(
        "/api/gradebook/tabs/update",
        headers=hdr,
        json={"sheet_tab": TAB, "cell_updates": [{"row_idx": 5, "class_col": COL_02_12, "date_label": "02.12", "student_name": "Інший", "class_grade": 4}]},
    )
    assert bad.status_code == 409
    # Columns were inserted in the sheet meanwhile: the column now holds another date
    moved = client.post(
        "/api/gradebook/tabs/update",
        headers=hdr,
        json={"sheet_tab": TAB, "cell_updates": [
            {"row_idx": 5, "class_col": COL_02_12, "date_label": "30.11", "student_name": "Іваненко Петро", "class_grade": 4}
        ]},
    )
    assert moved.status_code == 409
    assert len(fake_sheets) == 1  # nothing else was written
    six = client.post(
        "/api/gradebook/tabs/update",
        headers=hdr,
        json={"sheet_tab": TAB, "cell_updates": [{"row_idx": 5, "class_col": COL_02_12, "date_label": "02.12", "student_name": "Іваненко Петро", "class_grade": 6}]},
    )
    assert six.status_code == 422


def test_topic_autosync_after_an_lms_sync(client, make_user, fake_sheets) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        rec = UploadRecord(
            user_id=u.id,
            folder_name="f",
            course_name="UnityPro",
            lesson_date_str="02.12.2026 20:00",
            lms_status="synced",
            lms_lesson_name="02.12.26. Робота зі скриптами",
        )
        db.add(rec)
        db.commit()
        assert gs.try_autosync_topic_to_gradebook(db, u, rec) is True
        topic_req = fake_sheets[-1]["requests"][0]["updateCells"]
        assert topic_req["rows"][0]["values"][0] == {"userEnteredValue": {"stringValue": "Робота зі скриптами"}}

        # 30.11 already has a topic: it is never overwritten
        rec.lesson_date_str = "30.11.2026 20:00"
        n = len(fake_sheets)
        assert gs.try_autosync_topic_to_gradebook(db, u, rec) is False
        assert len(fake_sheets) == n


def test_topic_autosync_never_raises(make_user, monkeypatch) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)

    def boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("Google is down")

    monkeypatch.setattr(gs, "get_valid_sheets_credentials", boom)
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        rec = UploadRecord(user_id=u.id, folder_name="f", course_name="UnityPro", lesson_date_str="02.12.2026",
                           lms_status="synced", lms_lesson_name="02.12.26 Тема")
        assert gs.try_autosync_topic_to_gradebook(db, u, rec) is False


def test_tab_chosen_in_slot_settings_applies_to_every_slot_of_the_course(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr, course="UnityPro", tab="")
    slots = client.get("/api/schedule", headers=hdr).json()["slots"]
    s = slots[0]
    body = {
        "day_of_week": s["day_of_week"], "start_time": s["start_time"], "input_timezone": "Europe/Kyiv",
        "course_name": "UnityPro", "gradebook_sheet_tab": TAB,
    }
    assert client.put(f"/api/schedule/{s['id']}", headers=hdr, json=body).status_code == 200
    assert {x["gradebook_sheet_tab"] for x in client.get("/api/schedule", headers=hdr).json()["slots"]} == {TAB}

    # moving a lesson (no gradebook_sheet_tab in the request) keeps the binding
    body.pop("gradebook_sheet_tab")
    body["start_time"] = "21:00"
    assert client.put(f"/api/schedule/{s['id']}", headers=hdr, json=body).status_code == 200
    assert {x["gradebook_sheet_tab"] for x in client.get("/api/schedule", headers=hdr).json()["slots"]} == {TAB}


def _tabs_by_course(client, hdr) -> Dict[str, set]:  # type: ignore[no-untyped-def]
    out: Dict[str, set] = {}
    for x in client.get("/api/schedule", headers=hdr).json()["slots"]:
        out.setdefault(x["course_name"], set()).add(x["gradebook_sheet_tab"])
    return out


def test_a_slot_moved_to_another_course_takes_that_courses_tab(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr, course="A", tab="Tab A")
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        db.add(ScheduleSlot(user_id=u.id, day_of_week="Friday", start_time=time(18, 0), course_name="B", gradebook_sheet_tab="Tab B"))
        db.commit()
    s = next(x for x in client.get("/api/schedule", headers=hdr).json()["slots"] if x["gradebook_sheet_tab"] == "Tab A")
    body = {"day_of_week": s["source_day_of_week"], "start_time": s["source_start_time"], "input_timezone": "Europe/Kyiv"}
    assert client.put(f"/api/schedule/{s['id']}", headers=hdr, json={**body, "course_name": "B"}).status_code == 200
    assert _tabs_by_course(client, hdr)["B"] == {"Tab B"}

    # a plain rename to a name nobody uses yet keeps the group's tab
    assert client.put(f"/api/schedule/{s['id']}", headers=hdr, json={**body, "course_name": "B2"}).status_code == 200
    assert _tabs_by_course(client, hdr)["B2"] == {"Tab B"}


def test_schedule_import_does_not_carry_a_tab_to_another_course(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr, course="UnityPro", tab=TAB)
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        import_schedule_json(db, u, {"Monday": {"20:00": "Blender"}}, source_timezone="Europe/Kyiv")
    assert _tabs_by_course(client, hdr)["Blender"] == {""}


def test_a_missing_tab_does_not_hide_the_debts_of_other_courses(client, make_user, fake_sheets) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        db.add(ScheduleSlot(user_id=u.id, day_of_week="Friday", start_time=time(18, 0), course_name="Blender",
                            gradebook_sheet_tab="Перейменована"))
        db.commit()
    rem = client.get("/api/gradebook/reminders", headers=hdr).json()
    assert rem["by_course"] == {"UnityPro": 2}
    assert "Перейменована" in rem["error"]


def _add_slot(hdr, day: str, at: time, course: str, tab: str, series: str | None = None) -> int:  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        s = ScheduleSlot(user_id=u.id, day_of_week=day, start_time=at, course_name=course, gradebook_sheet_tab=tab,
                         external_event_series_id=series)
        db.add(s)
        db.commit()
        return s.id


def test_import_that_swaps_or_replaces_lessons_keeps_the_bindings(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    _add_slot(hdr, "Monday", time(18, 0), "X", "Tab X")
    _add_slot(hdr, "Tuesday", time(18, 0), "Y", "Tab Y")
    swapped = {"Monday": {"18:00": "Y"}, "Tuesday": {"18:00": "X"}}
    for replace in (False, True):
        with SessionLocal() as db:
            u = db.query(User).filter(User.email == _email(hdr)).one()
            import_schedule_json(db, u, swapped, replace_existing=replace, source_timezone="Europe/Kyiv")
        assert _tabs_by_course(client, hdr) == {"X": {"Tab X"}, "Y": {"Tab Y"}}


def test_calendar_sync_that_moves_a_lesson_keeps_the_binding(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    old = _add_slot(hdr, "Monday", time(18, 0), "X", "Tab X", series="s1")
    item = {"raw_title": "X", "course_name": "X", "school_day_of_week": "Tuesday", "school_start_time": "18:00"}
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        res = apply_calendar_sync(db, u, [item], delete_slot_ids=[old])
    assert res["slots_deleted"] == 1 and res["slots_created"] == 1
    assert _tabs_by_course(client, hdr) == {"X": {"Tab X"}}


def test_a_new_lesson_inherits_the_tab_unless_the_teacher_unbinds_it(client, make_user) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr, course="X", tab="Tab X")
    body = {"day_of_week": "Friday", "start_time": "10:00", "input_timezone": "Europe/Kyiv", "course_name": "X"}
    assert client.post("/api/schedule", headers=hdr, json=body).json()["slot"]["gradebook_sheet_tab"] == "Tab X"
    body.update(start_time="12:00", gradebook_sheet_tab="")
    assert client.post("/api/schedule", headers=hdr, json=body).status_code == 200
    assert _tabs_by_course(client, hdr) == {"X": {""}}


def test_autofill_sees_unsaved_attendance(client, make_user, fake_sheets) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)
    body = {"sheet_tab": TAB, "lesson_dates": ["2026-12-07"], "mark_all_present_if_unmarked": True}
    everyone = client.post("/api/gradebook/autofill-preview", headers=hdr, json=body).json()["cell_proposals"]
    assert {p["row_idx"] for p in everyone} == {5, 6}
    # only one student is marked present in the popup: the other one is absent
    mine = {"row_idx": 5, "class_col": COL_07_12, "date_label": "07.12", "student_name": "Іваненко Петро", "attended": True}
    r = client.post("/api/gradebook/autofill-preview", headers=hdr, json={**body, "pending_edits": [mine]})
    assert [(p["row_idx"], "attended" in p, "class_grade" in p) for p in r.json()["cell_proposals"]] == [(5, False, True)]


def test_bulk_lms_retry_also_fills_topics(client, make_user, fake_sheets, monkeypatch) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == _email(hdr)).one()
        db.add(UploadRecord(user_id=u.id, folder_name="f", course_name="UnityPro", lesson_date_str="02.12.2026 20:00",
                            youtube_url="https://youtu.be/x", lms_status="auth_error"))
        db.commit()

    def synced(db: Any, user: Any, rec: UploadRecord) -> UploadRecord:
        rec.lms_status, rec.lms_lesson_name = "synced", "02.12.26. Скрипти"
        db.commit()
        return rec

    monkeypatch.setattr("app.api.lms.sync_single_upload_record", synced)
    assert client.post("/api/lms/retry-pending", headers=hdr).json()["gradebook_topics_synced"] == 1
    assert len(fake_sheets) == 1


def test_a_long_date_cell_is_not_rejected_by_length(client, make_user, fake_sheets) -> None:
    hdr = make_user(role="superadmin")
    _connect(hdr)
    upd = {"row_idx": 5, "class_col": COL_02_12, "date_label": "02.12 (перенесено з понеділка 30.11)",
           "student_name": "Іваненко Петро", "class_grade": 4}
    # reaches the comparison with the sheet (409: the fixture says "02.12"), not a 422
    assert client.post("/api/gradebook/tabs/update", headers=hdr, json={"sheet_tab": TAB, "cell_updates": [upd]}).status_code == 409
