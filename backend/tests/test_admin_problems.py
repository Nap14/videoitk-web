from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.api import uploads as uploads_api
from app.core.database import SessionLocal
from app.models.entities import UploadRecord, User
from app.services import lms_service
from app.services.lms_service import SendPulseLmsClient

URL = "https://youtu.be/AAAAAAAAAAA"


def _add(hdr, **fields) -> int:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == hdr["X-Test-Email"]).one()
        data = {"folder_name": "f", "course_name": "Python", "lesson_date_str": "16.12.2026 18:00", **fields}
        rec = UploadRecord(user_id=user.id, **data)
        db.add(rec)
        db.commit()
        return rec.id


def _listed(client, boss) -> dict:
    r = client.get("/api/admin/problems", headers=boss)
    assert r.status_code == 200, r.text
    return {p["id"]: p for p in r.json()["problems"]}


def test_problems_are_for_the_superadmin_only(client, make_user) -> None:
    assert client.get("/api/admin/problems").status_code == 401
    for role in ("teacher", "admin"):
        assert client.get("/api/admin/problems", headers=make_user(role=role)).status_code == 403


def test_lists_what_failed_and_hides_what_is_fine(client, make_user) -> None:
    boss, t = make_user(role="superadmin"), make_user()
    old = datetime.now(timezone.utc) - timedelta(days=15)
    hours_ago = datetime.now(timezone.utc) - timedelta(hours=4)

    def on_youtube(n: int, **fields) -> int:
        return _add(t, course_name=f"c{n}", youtube_status="uploaded", youtube_url=URL, **fields)

    no_lesson = on_youtube(1, lms_status="failed", lms_details="Урок з датою '16.12.26' не знайдено в курсі 5")
    conflict = on_youtube(2, lms_status="failed", lms_details="Помилка API SendPulse (409)")
    token = on_youtube(3, lms_status="auth_error", lms_details="Токен LMS стух (401/403)")
    playlist = on_youtube(4, lms_status="synced", youtube_details="помилка плейлиста: 403")
    broken = _add(t, course_name="c5", youtube_status="failed", youtube_details="Failed to fetch")
    stuck = _add(t, course_name="c6", youtube_status="uploading", updated_at=hours_ago)
    fine = [
        on_youtube(7, lms_status="synced"),
        on_youtube(8, lms_status="skipped"),
        on_youtube(9, lms_status="failed", created_at=old),
        _add(t, course_name="c10", youtube_status="uploading"),
    ]

    got = _listed(client, boss)
    assert not set(fine) & set(got)
    assert {i: got[i]["kind"] for i in (no_lesson, conflict, token, playlist, broken, stuck)} == {
        no_lesson: "lms", conflict: "lms", token: "lms", playlist: "channel", broken: "youtube", stuck: "youtube",
    }
    assert got[broken]["details"] == "Failed to fetch" and got[broken]["teacher"]
    assert got[no_lesson]["guide"]["title"] == "У курсі LMS немає уроку з цією датою"
    assert got[conflict]["guide"]["title"] == "Урок зараз відкритий у SendPulse"
    assert got[token]["guide"]["title"].startswith("Токен LMS")
    assert got[stuck]["guide"]["title"] == got[broken]["guide"]["title"] == "Завантаження обірвалося"
    assert got[playlist]["guide"]


def test_a_problem_disappears_once_the_same_video_is_done(client, make_user) -> None:
    boss, t, other = make_user(role="superadmin"), make_user(), make_user()
    # the video is on YouTube; later tries of the same file, under another lesson time, failed
    lms = _add(t, youtube_status="uploaded", youtube_url=URL, lms_status="failed", file_fingerprint="same")
    again = _add(t, lesson_date_str="16.12.2026 19:00", youtube_status="failed", file_fingerprint="same")
    foreign = _add(other, youtube_status="failed", file_fingerprint="same")
    twice = [_add(t, course_name="Unity", youtube_status="failed") for _ in range(2)]

    got = _listed(client, boss)
    assert lms in got and again not in got
    assert foreign in got  # another teacher's file is another video
    assert twice[0] not in got and twice[1] in got  # tries of one video: the newest only

    _add(t, course_name="Unity", youtube_status="uploaded", youtube_url=URL, lms_status="synced")
    _add(t, youtube_status="uploaded", youtube_url=URL, lms_status="synced", file_fingerprint="same")
    got = _listed(client, boss)
    assert lms not in got and twice[1] not in got


def test_refused_youtube_session_is_kept_as_a_failed_upload(client, make_user, monkeypatch) -> None:
    boss, t = make_user(role="superadmin"), make_user()

    def refuse(**_kw):
        raise RuntimeError("YouTube не створив сесію завантаження (400): " + "x" * 600)

    monkeypatch.setattr(uploads_api, "get_valid_youtube_credentials", lambda db, user: (object(), "personal"))
    monkeypatch.setattr(uploads_api, "init_resumable_upload", refuse)
    body = {"folder_name": "a", "lesson_date_str": "16.12.2026 18:00", "course_name": "Ліміт", "file_size_bytes": 10}
    assert client.post("/api/uploads/init", headers=t, json=body).status_code == 502

    (problem,) = [p for p in _listed(client, boss).values() if p["course"] == "Ліміт"]
    assert "не створив сесію" in problem["details"] and len(problem["details"]) <= 512


@pytest.fixture
def sendpulse(monkeypatch):
    """SendPulse with one lesson; `answers` are the replies to saving it, in turn."""
    state = SimpleNamespace(answers=[], saved=[], reads=0)

    def get(url, **_kw):
        if url.endswith("/content"):
            state.reads += 1
            data = [{"id": 7, "content": [], "version": state.reads}]
        else:
            data = [{"lessons": [{"id": 7, "name": "16.12.26 Ялинка"}]}]
        return SimpleNamespace(status_code=200, json=lambda: data)

    def put(_url, json, **_kw):
        state.saved.append(json)
        code, reply = state.answers.pop(0)
        return SimpleNamespace(status_code=code, json=lambda: reply)

    monkeypatch.setattr(lms_service.requests, "get", get)
    monkeypatch.setattr(lms_service.requests, "put", put)
    monkeypatch.setattr(lms_service.time, "sleep", lambda _s: None)
    state.sync = lambda: SendPulseLmsClient("tok").sync_video("1", "5", datetime(2026, 12, 16), URL)
    return state


def test_conflict_is_retried_with_the_fresh_lesson(sendpulse) -> None:
    sendpulse.answers = [(409, {}), (200, {})]
    assert sendpulse.sync()[0] == "synced"
    assert [b["version"] for b in sendpulse.saved] == [1, 2]
    assert all(len(b["content"]) == 1 for b in sendpulse.saved)  # one button, not one per try


def test_refusal_keeps_the_reason_from_sendpulse(sendpulse) -> None:
    sendpulse.answers = [(409, {"message": "Lesson is\n being edited"})] * 3
    status, name, details = sendpulse.sync()
    assert (status, name) == ("failed", "16.12.26 Ялинка")
    assert details == "Помилка API SendPulse (409): Lesson is being edited"

    sendpulse.answers = [(422, ["odd"])]
    assert sendpulse.sync()[2] == "Помилка API SendPulse (422)"


def _resolve(client, hdr, rec: int, resolved: bool = True):
    return client.put(f"/api/admin/problems/{rec}/resolved", headers=hdr, json={"resolved": resolved})


def test_solved_problem_is_hidden_and_can_be_taken_back(client, make_user) -> None:
    boss, t = make_user(role="superadmin"), make_user()
    rec = _add(t, youtube_status="uploaded", youtube_url=URL, lms_status="synced", youtube_details="помилка обкладинки: 403")
    fine = _add(t, course_name="ok", youtube_status="uploaded", youtube_url=URL, lms_status="synced")
    before = _listed(client, boss)[rec]

    for role in ("teacher", "admin"):
        assert _resolve(client, make_user(role=role), rec).status_code == 403
    assert _resolve(client, boss, fine).status_code == 404
    assert _resolve(client, boss, 10**8).status_code == 404

    assert _resolve(client, boss, rec).status_code == 200
    assert rec not in _listed(client, boss)
    assert _resolve(client, boss, rec, False).status_code == 200
    assert _listed(client, boss)[rec] == before  # the time of the error did not move


def test_solved_problem_returns_when_the_sync_fails_again(client, make_user, sendpulse) -> None:
    boss, t = make_user(role="superadmin"), make_user()
    details = "Не вказано LMS School ID"
    rec = _add(t, youtube_status="uploaded", youtube_url=URL, lms_course_id="5", lms_status="failed", lms_details=details)
    older = _add(t, course_name="Go", youtube_status="failed")
    newer = _add(t, course_name="Go", youtube_status="failed")
    for i in (rec, newer):
        assert _resolve(client, boss, i).status_code == 200
    assert not {rec, older, newer} & set(_listed(client, boss))

    assert client.post(f"/api/lms/sync-record/{rec}", headers=t).json()["lms_status"] != "synced"  # no token
    assert rec in _listed(client, boss)
