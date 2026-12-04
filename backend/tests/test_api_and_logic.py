from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import time
from pathlib import Path

# Point DATA_DIR and DATABASE_URL to a clean temp dir before importing app
_TMP_DIR = tempfile.mkdtemp(prefix="videoitk_test_")
os.environ["DATA_DIR"] = _TMP_DIR
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMP_DIR) / 'test.db'}"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def _make_fake_jwt(exp_offset_seconds: int) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"exp": int(time.time()) + exp_offset_seconds}).encode())
        .decode()
        .rstrip("=")
    )
    return f"{header}.{payload}.signature"


def test_teacher_isolation_lms_indicators_thumbnails_and_schedule() -> None:
    # 1. Register Teacher A and Teacher B
    r1 = client.post(
        "/api/auth/register",
        json={"email": "teacher_a@itk.ua", "name": "Олена", "password": "password123", "timezone": "Europe/Kyiv"},
    )
    assert r1.status_code == 200
    tok_a = r1.json()["access_token"]
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    # Initially red because no LMS token
    assert r1.json()["user"]["lms_health"]["color"] == "red"

    r2 = client.post(
        "/api/auth/register",
        json={"email": "teacher_b@itk.ua", "name": "Максим", "password": "password123", "timezone": "Europe/Warsaw"},
    )
    assert r2.status_code == 200
    tok_b = r2.json()["access_token"]
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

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

    # Teacher B still has red (isolated!)
    me_b = client.get("/api/auth/me", headers=hdr_b).json()["user"]
    assert me_b["lms_health"]["color"] == "red"

    # 3. Import schedule.json BEFORE uploading thumbnails, then upload thumbnail and verify auto-linking!
    sched_json = {
        "Monday": {
            "18:00": {
                "name": "Рибчук/GameSpace/Олена",
                "thumbnail": "GS.png",
                "lms_course_id": "44988",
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

    # Upload an image named GS.png for Teacher A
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

    # Teacher B cannot see Teacher A's thumbnails or schedule!
    assert client.get("/api/thumbnails", headers=hdr_b).json()["thumbnails"] == []
    assert client.get("/api/schedule", headers=hdr_b).json()["slots"] == []

    # Teacher A's schedule slot automatically linked GS.png!
    slots_a = client.get("/api/schedule", headers=hdr_a).json()["slots"]
    assert len(slots_a) == 1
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
    assert items[0]["youtube_title"] == "Рибчук/GameSpace/Олена/09.11.2026 Ч1"
    assert items[1]["part_suffix"] == " Ч2"
    assert items[1]["youtube_title"] == "Рибчук/GameSpace/Олена/09.11.2026 Ч2"


def test_large_thumbnail_autocompression_and_sendpulse_buttons() -> None:
    from app.services.lms_service import SendPulseContentService

    # 1. Test >2MB noisy PNG auto-compression below YouTube's 2MB limit
    r = client.post(
        "/api/auth/register",
        json={"email": "heavy_img@itk.ua", "name": "Іван", "password": "password123", "timezone": "Europe/Kyiv"},
    )
    hdr = {"Authorization": f"Bearer {r.json()['access_token']}"}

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

