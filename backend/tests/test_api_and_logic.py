from __future__ import annotations

import base64
import io
import json
import os
import time
from datetime import time as dt_time

from PIL import Image

from app.core.database import SessionLocal
from app.models.entities import ScheduleSlot, User


def _make_fake_jwt(exp_offset_seconds: int) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"exp": int(time.time()) + exp_offset_seconds}).encode())
        .decode()
        .rstrip("=")
    )
    return f"{header}.{payload}.signature"


def test_teacher_isolation_lms_indicators_thumbnails_and_schedule(client, make_user) -> None:
    # 1. Teacher A is superadmin (created via CLI/DB), Teacher B is a regular teacher
    hdr_a = make_user(role="superadmin", timezone="Europe/Kyiv", email="teacher_a@itk.ua")
    hdr_b = make_user(role="teacher", timezone="Europe/Warsaw", email="teacher_b@itk.ua")
    # Initially red because no LMS token
    assert client.get("/api/auth/me", headers=hdr_a).json()["user"]["lms_health"]["color"] == "red"

    # Teacher B (role=teacher) CANNOT change global School ID
    forbidden_sid = client.patch("/api/auth/profile", headers=hdr_b, json={"lms_school_id": "888"})
    assert forbidden_sid.status_code == 403
    # The Google OAuth client comes only from .env: there is no upload endpoint for anybody
    no_secret_upload = client.post(
        "/api/youtube/client-secret",
        headers=hdr_a,
        files={"file": ("client_secret.json", b'{"web":{"client_id":"x"}}', "application/json")},
    )
    assert no_secret_upload.status_code in (404, 405)

    # 2. Test LMS token status transitions: Red -> Yellow (<=2h) -> Green (>2h + school_id)
    expired_jwt = _make_fake_jwt(-300)
    res_exp = client.put(
        "/api/lms/token",
        headers=hdr_a,
        json={"lms_token": f"Bearer {expired_jwt}", "lms_school_id": "999", "verify_online": False},
    )
    assert res_exp.status_code == 200
    assert res_exp.json()["color"] == "red"

    soon_jwt = _make_fake_jwt(1800)  # 30 mins left -> yellow
    res_yel = client.put(
        "/api/lms/token",
        headers=hdr_a,
        json={"lms_token": soon_jwt, "lms_school_id": "999", "verify_online": False},
    )
    assert res_yel.json()["color"] == "yellow"

    fresh_jwt = _make_fake_jwt(8 * 3600)  # 8 hours left -> green
    res_grn = client.put(
        "/api/lms/token",
        headers=hdr_a,
        json={"lms_token": fresh_jwt, "lms_school_id": "999", "verify_online": False},
    )
    assert res_grn.json()["color"] == "green"

    # Teacher B still has red (isolated token!) but inherits global school_id = "999" set by superadmin!
    me_b = client.get("/api/auth/me", headers=hdr_b).json()["user"]
    assert me_b["lms_health"]["color"] == "red"
    assert me_b["lms_school_id"] == "999"

    # 3. Upload thumbnail GS.png for Teacher A, then import schedule.json and verify pure FK thumbnail_id!
    img = Image.new("RGB", (800, 450), color=(20, 120, 200))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    up_thumb = client.post(
        "/api/thumbnails",
        headers=hdr_a,
        files=[("files", ("GS.png", buf.getvalue(), "image/png"))],
    )
    assert up_thumb.status_code == 200
    thumb_id = up_thumb.json()["uploaded"][0]["id"]

    sched_json = {
        "Monday": {
            "18:00": {
                "name": "Коваленко/GameSpace/Олена",
                "thumbnail": "GS.png",
                "lms_course_id": "10101",
                "duration": 50,
                "color": "#009f9f",
            }
        }
    }
    imp = client.post(
        "/api/schedule/import",
        headers=hdr_a,
        files={"file": ("schedule.json", json.dumps(sched_json).encode("utf-8"), "application/json")},
    )
    assert imp.status_code == 200
    assert imp.json()["imported"] == 1

    # Teacher B cannot see Teacher A's private thumbnails or schedule!
    assert client.get("/api/thumbnails", headers=hdr_b).json()["thumbnails"] == []
    assert client.get("/api/schedule", headers=hdr_b).json()["slots"] == []

    # Teacher A shares GS.png -> Teacher B now sees it as shared, but cannot unshare it!
    share_res = client.patch(
        f"/api/thumbnails/{thumb_id}/share",
        headers=hdr_a,
        json={"is_shared": True},
    )
    assert share_res.status_code == 200 and share_res.json()["thumbnail"]["is_shared"] is True
    thumbs_b = client.get("/api/thumbnails", headers=hdr_b).json()["thumbnails"]
    assert len(thumbs_b) == 1 and thumbs_b[0]["is_shared"] is True and thumbs_b[0]["is_owner"] is False
    assert client.patch(f"/api/thumbnails/{thumb_id}/share", headers=hdr_b, json={"is_shared": False}).status_code == 403

    # ScheduleSlot is stored as real SQL TIME in SCHOOL time (Kyiv wall clock), LMS token encrypted at rest
    with SessionLocal() as db:
        raw_slot = db.query(ScheduleSlot).first()
        assert raw_slot is not None
        assert isinstance(raw_slot.start_time, dt_time)
        assert (raw_slot.day_of_week, raw_slot.start_time.hour, raw_slot.timezone) == ("Monday", 18, "Europe/Kyiv")

        u_a_row = db.query(User).filter(User.email == "teacher_a@itk.ua").first()
        assert u_a_row is not None
        assert u_a_row.lms_token_encrypted != fresh_jwt  # Encrypted via Fernet!
        assert u_a_row.lms_token == fresh_jwt

    # Teacher A's schedule slot automatically linked GS.png and returns 18:00 in Europe/Kyiv!
    slots_a = client.get("/api/schedule", headers=hdr_a).json()["slots"]
    assert len(slots_a) == 1
    assert slots_a[0]["start_time"] == "18:00"
    assert slots_a[0]["thumbnail_id"] == thumb_id

    # 4. Test timezone-aware Zoom folder preview + Ч1 / Ч2 multi-part lesson detection!
    # Teacher A's schedule has Monday 18:00 in Europe/Kyiv (UTC+2 in November).
    # Suppose Teacher A recorded on a laptop set to Europe/Warsaw (UTC+1 -> 17:00 Warsaw == 18:00 Kyiv!)
    preview = client.post(
        "/api/uploads/preview",
        headers=hdr_a,
        json={
            "recording_timezone": "Europe/Warsaw",
            "folders": [
                {"folder_name": "2026-11-09 17.00.10 Zoom Meeting", "mp4_filename": "video1.mp4", "size_bytes": 1000},
                {"folder_name": "2026-11-09 17.28.00 Zoom Meeting", "mp4_filename": "video2.mp4", "size_bytes": 2000},
            ],
        },
    )
    assert preview.status_code == 200
    items = preview.json()["items"]
    assert len(items) == 2
    assert items[0]["status"] == "ready"
    assert items[0]["part_suffix"] == " Ч1"
    assert items[0]["youtube_title"] == "Коваленко/GameSpace/Олена/09.11.2026 Ч1"
    assert items[1]["part_suffix"] == " Ч2"
    assert items[1]["youtube_title"] == "Коваленко/GameSpace/Олена/09.11.2026 Ч2"


def test_large_thumbnail_autocompression_and_sendpulse_buttons(client, make_user) -> None:
    from app.services.lms_service import SendPulseContentService

    # 1. Test >2MB noisy PNG auto-compression below YouTube's 2MB limit
    hdr = make_user()

    # Generate high-entropy image > 2.5 MB in PNG
    raw_noise = os.urandom(1200 * 1000 * 3)
    big_img = Image.frombytes("RGB", (1200, 1000), raw_noise)
    png_buf = io.BytesIO()
    big_img.save(png_buf, format="PNG")
    assert len(png_buf.getvalue()) > 2_097_152

    res = client.post(
        "/api/thumbnails",
        headers=hdr,
        files=[("files", ("HugeBanner.png", png_buf.getvalue(), "image/png"))],
    )
    assert res.status_code == 200
    meta = res.json()["uploaded"][0]
    assert meta["was_compressed"] is True
    assert meta["size_bytes"] < 2_000_000

    # 2. Test SendPulse ContentService adding Відео 1 and Відео 2 without duplicating identical URLs
    cs = SendPulseContentService()
    step1 = cs.update_video({"content": []}, "https://youtu.be/abc111")
    assert len(step1["content"]) == 1
    assert step1["content"][0]["element"]["data"]["button"]["label"] == "Відео 1"

    # Duplicate URL should not add a second button
    step_dup = cs.update_video(step1, "https://youtu.be/abc111")
    assert len(step_dup["content"]) == 1

    # Second part (Ч2) adds Відео 2
    step2 = cs.update_video(step1, "https://youtu.be/abc222")
    assert len(step2["content"]) == 2
    assert step2["content"][1]["element"]["data"]["button"]["label"] == "Відео 2"

