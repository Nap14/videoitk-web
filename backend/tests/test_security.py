from __future__ import annotations

import io
import time

import jwt
import pytest
from PIL import Image

from app.api.youtube import safe_return_url
from app.core.config import KNOWN_WEAK_SECRETS, _resolve_secret, settings
from app.core.security import create_purpose_token, validate_password_strength


# --- secrets ---------------------------------------------------------------------------------

def test_weak_or_short_secrets_are_rejected(monkeypatch, tmp_path) -> None:
    for weak in KNOWN_WEAK_SECRETS:
        monkeypatch.setenv("X_SECRET", weak)
        with pytest.raises(RuntimeError):
            _resolve_secret("X_SECRET", tmp_path / "x")
    monkeypatch.setenv("X_SECRET", "short")
    with pytest.raises(RuntimeError):
        _resolve_secret("X_SECRET", tmp_path / "x")


def test_missing_secret_is_generated_once_and_persisted(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("X_SECRET", raising=False)
    first = _resolve_secret("X_SECRET", tmp_path / "s")
    assert len(first) >= 32 and first not in KNOWN_WEAK_SECRETS
    assert _resolve_secret("X_SECRET", tmp_path / "s") == first


def test_forged_token_with_old_default_secret_is_rejected(client, make_user) -> None:
    make_user(role="superadmin")
    forged = jwt.encode({"sub": "1", "exp": int(time.time()) + 3600}, "change-this-secret-in-production", algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


# --- passwords & login -----------------------------------------------------------------------

@pytest.mark.parametrize(
    "pw,ok",
    [("short1", False), ("onlyletters", False), ("12345678", False), ("good pass 1", True), ("Пароль123", True),
     ("a1" + "я" * 40, False), (" leading1x", False)],
)
def test_password_policy(pw: str, ok: bool) -> None:
    assert (validate_password_strength(pw) is None) is ok


def test_login_is_rate_limited(client, make_user) -> None:
    hdr = make_user()
    email = hdr["X-Test-Email"]
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": email, "password": "wrong-pass1"}).status_code == 401
    blocked = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_change_password(client, make_user) -> None:
    hdr = make_user()
    bad = client.post("/api/auth/change-password", headers=hdr, json={"current_password": "nope", "new_password": "newpass123"})
    assert bad.status_code == 400
    weak = client.post("/api/auth/change-password", headers=hdr, json={"current_password": "password123", "new_password": "x"})
    assert weak.status_code == 400
    ok = client.post("/api/auth/change-password", headers=hdr, json={"current_password": "password123", "new_password": "newpass123"})
    assert ok.status_code == 200
    assert client.post("/api/auth/login", json={"email": hdr["X-Test-Email"], "password": "newpass123"}).status_code == 200


# --- invites ---------------------------------------------------------------------------------

def _register(client, token: str, email: str, password: str = "password123"):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/auth/register",
        json={"email": email, "name": "Новий", "password": password, "timezone": "Europe/Kyiv", "invite_token": token},
    )


def test_registration_requires_valid_single_use_invite(client, make_user) -> None:
    admin = make_user(role="admin")
    teacher = make_user()

    assert _register(client, "", "noinvite@itk.ua").status_code == 403
    assert _register(client, "made-up-token", "noinvite@itk.ua").status_code == 403
    assert client.post("/api/auth/invites", headers=teacher, json={}).status_code == 403

    created = client.post("/api/auth/invites", headers=admin, json={})
    assert created.status_code == 200
    token = created.json()["token"]
    assert client.get(f"/api/auth/invites/{token}").json()["valid"] is True

    assert _register(client, token, "weak@itk.ua", password="123").status_code == 400  # weak password, invite kept
    r = _register(client, token, "invited@itk.ua")
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "teacher"

    assert _register(client, token, "second@itk.ua").status_code == 403  # single use
    assert client.get(f"/api/auth/invites/{token}").status_code == 404
    statuses = {i["id"]: i["status"] for i in client.get("/api/auth/invites", headers=admin).json()["invites"]}
    assert statuses[created.json()["invite"]["id"]] == "used"


def test_invite_locked_to_email_and_revocable(client, make_user) -> None:
    admin = make_user(role="superadmin")
    locked = client.post("/api/auth/invites", headers=admin, json={"email": "Only@ITK.ua"}).json()
    assert _register(client, locked["token"], "other@itk.ua").status_code == 403
    assert _register(client, locked["token"], "only@itk.ua").status_code == 200

    rev = client.post("/api/auth/invites", headers=admin, json={}).json()
    assert client.delete(f"/api/auth/invites/{rev['invite']['id']}", headers=admin).json()["invite"]["status"] == "revoked"
    assert _register(client, rev["token"], "late@itk.ua").status_code == 403


# --- OAuth -----------------------------------------------------------------------------------

def test_safe_return_url() -> None:
    assert safe_return_url("/settings") == "/settings"
    assert safe_return_url("http://localhost:5173") == "http://localhost:5173"
    assert safe_return_url("http://localhost:5173/settings?x=1") == "http://localhost:5173/settings?x=1"
    for evil in ("https://evil.com", "//evil.com", "/\\evil.com", "javascript:alert(1)", "http://localhost:5173.evil.com"):
        assert safe_return_url(evil) == "/"


def test_oauth_callback_rejects_bad_state_and_handles_cancel(client, make_user) -> None:
    make_user()
    assert client.get("/api/youtube/oauth/callback?code=x&state=garbage").status_code == 400

    expired = jwt.encode(
        {"uid": 1, "ret": "/", "purpose": "oauth_state", "exp": int(time.time()) - 5}, settings.JWT_SECRET, algorithm="HS256"
    )
    assert client.get(f"/api/youtube/oauth/callback?code=x&state={expired}").status_code == 400

    # Old-style state without exp/purpose is not accepted any more
    legacy = jwt.encode({"uid": 1, "ret": "https://evil.com"}, settings.JWT_SECRET, algorithm="HS256")
    assert client.get(f"/api/youtube/oauth/callback?code=x&state={legacy}").status_code == 400

    # User pressed "Cancel" on Google -> back to the app with youtube=error, never to a foreign site
    state = create_purpose_token("oauth_state", {"uid": 1, "ret": "https://evil.com"}, 600)
    r = client.get(f"/api/youtube/oauth/callback?error=access_denied&state={state}", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == "/?youtube=error"


def test_purpose_token_cannot_be_used_as_session(client, make_user) -> None:
    make_user()
    tok = create_purpose_token("thumb", {"tid": 1, "sub": "1"}, 600)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


# --- thumbnails ------------------------------------------------------------------------------

def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), (1, 2, 3)).save(buf, format="PNG")
    return buf.getvalue()


def test_thumbnail_signed_link(client, make_user) -> None:
    hdr = make_user()
    up = client.post("/api/thumbnails", headers=hdr, files=[("files", ("a.png", _png(), "image/png"))]).json()["uploaded"][0]
    url = up["image_url"]
    assert "sig=" in url and "token=" not in url
    assert client.get(url).status_code == 200
    tid = up["id"]
    assert client.get(f"/api/thumbnails/{tid}/image").status_code == 401
    other_sig = create_purpose_token("thumb", {"tid": tid + 999}, 600)
    assert client.get(f"/api/thumbnails/{tid}/image?sig={other_sig}").status_code == 401
    # A session token is not a valid image signature
    assert client.get(f"/api/thumbnails/{tid}/image?sig={hdr['Authorization'][7:]}").status_code == 401


def test_thumbnail_size_limit(client, make_user) -> None:
    hdr = make_user()
    big = b"\x89PNG" + b"0" * (settings.MAX_THUMBNAIL_UPLOAD_BYTES + 10)
    r = client.post("/api/thumbnails", headers=hdr, files=[("files", ("big.png", big, "image/png"))])
    assert r.status_code == 400
    assert "20 МБ" in r.json()["detail"]


# --- uploads ---------------------------------------------------------------------------------

def test_complete_rejects_malformed_video_id(client, make_user) -> None:
    from app.core.database import SessionLocal
    from app.models.entities import UploadRecord, User

    hdr = make_user()
    with SessionLocal() as db:
        uid = db.query(User).filter(User.email == hdr["X-Test-Email"]).one().id
        rec = UploadRecord(user_id=uid, folder_name="f", lesson_date_str="01.01.2026 10:00", youtube_status="uploading")
        db.add(rec)
        db.commit()
        rid = rec.id
    for bad in ("../../x", "abc", "<script>1234", "a" * 12):
        r = client.post(f"/api/uploads/{rid}/complete", headers=hdr, json={"youtube_video_id": bad, "sync_lms": False})
        assert r.status_code in (400, 422), bad


def test_chunk_proxy_forwards_and_reports_range(client, make_user, monkeypatch) -> None:
    from app.api import uploads as uploads_api
    from app.core.database import SessionLocal
    from app.models.entities import UploadRecord, User

    hdr = make_user()
    with SessionLocal() as db:
        uid = db.query(User).filter(User.email == hdr["X-Test-Email"]).one().id
        rec = UploadRecord(user_id=uid, folder_name="f", resumable_upload_url="https://upload.example/session", youtube_status="uploading")
        db.add(rec)
        db.commit()
        rid = rec.id

    calls = []

    def fake_proxy(resumable_url, chunk_bytes, content_range, content_type):  # type: ignore[no-untyped-def]
        calls.append((resumable_url, len(chunk_bytes), content_range))
        if content_range.startswith("bytes */"):
            return 308, None, "bytes=0-99"
        return 308, None, "bytes=0-49"

    monkeypatch.setattr(uploads_api, "proxy_chunk_to_youtube", fake_proxy)
    h = {**hdr, "X-Upload-Content-Range": "bytes 0-99/1000", "Content-Type": "video/mp4"}
    r = client.put(f"/api/uploads/{rid}/chunk", headers=h, content=b"x" * 100)
    assert r.json() == {"status": "incomplete", "range": "bytes=0-49"}
    status = client.put(f"/api/uploads/{rid}/chunk", headers={**hdr, "X-Upload-Content-Range": "bytes */1000"}, content=b"")
    assert status.json()["range"] == "bytes=0-99"
    assert client.put(f"/api/uploads/{rid}/chunk", headers={**hdr, "X-Upload-Content-Range": "nonsense"}, content=b"").status_code == 400
