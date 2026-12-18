from __future__ import annotations

import csv
import io
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.lms import sync_single_upload_record
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import UploadRecord, User
from app.services.google_sheets_service import try_autosync_topic_to_gradebook
from app.services.lms_service import inspect_lms_token
from app.services.schedule_matcher import file_fingerprint, preview_scanned_folders
from app.services.thumbnail_service import usable_thumbnail_id
from app.services.youtube_service import (
    apply_post_upload_actions,
    get_valid_youtube_credentials,
    init_resumable_upload,
    proxy_chunk_to_youtube,
    split_course_part,
)

logger = logging.getLogger("videoitk.uploads")

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
CONTENT_RANGE_RE = re.compile(r"^bytes (\d+-\d+|\*)/\d+$")
MAX_PROXY_CHUNK_BYTES = 64 * 1024 * 1024

# Human-readable labels for CSV reports (DB keeps the English codes)
YOUTUBE_STATUS_LABELS = {
    "pending": "Очікує",
    "uploading": "Завантажується",
    "uploaded": "Завантажено",
    "already_uploaded": "Вже на YouTube",
    "failed": "Помилка завантаження",
}
LMS_STATUS_LABELS = {
    "pending": "Очікує",
    "synced": "Додано в LMS",
    "failed": "Помилка LMS",
    "auth_error": "Токен LMS недійсний",
    "skipped": "Пропущено",
}


class ScannedFolderItem(BaseModel):
    folder_name: str
    mp4_filename: str = ""
    size_bytes: int = 0
    marker_video_id: Optional[str] = None
    file_mtime_ms: Optional[int] = Field(default=None, ge=0)


class PreviewRequest(BaseModel):
    recording_timezone: str = Field(default="Europe/Kyiv")
    folders: List[ScannedFolderItem]


class InitUploadRequest(BaseModel):
    folder_name: str
    recording_dt_iso: str = ""
    lesson_date_str: str
    timezone_used: str = "Europe/Kyiv"
    course_name: str
    part_suffix: str = ""
    lms_course_id: str = ""
    thumbnail_id: Optional[int] = None
    file_size_bytes: int = Field(..., gt=0)
    file_mtime_ms: Optional[int] = Field(default=None, ge=0)
    mime_type: str = "video/mp4"


class CompleteUploadRequest(BaseModel):
    youtube_video_id: str = Field(..., max_length=32)
    sync_lms: bool = True


def serialize_record(r: UploadRecord) -> Dict[str, Any]:
    return {
        "id": r.id,
        "folder_name": r.folder_name,
        "recording_dt_iso": r.recording_dt_iso,
        "lesson_date_str": r.lesson_date_str,
        "timezone_used": r.timezone_used,
        "course_name": r.course_name,
        "part_suffix": r.part_suffix,
        "lms_course_id": r.lms_course_id,
        "thumbnail_id": r.thumbnail_id,
        "youtube_video_id": r.youtube_video_id,
        "youtube_url": r.youtube_url,
        "youtube_status": r.youtube_status,
        "youtube_details": r.youtube_details,
        "lms_lesson_name": r.lms_lesson_name,
        "lms_status": r.lms_status,
        "lms_details": r.lms_details,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.post(
    "/preview",
    summary="Match Zoom folders to lessons",
    description="Uploads nothing: finds the lesson in the schedule by the recording time.",
)
def preview_folders(
    req: PreviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    raw_items = [item.model_dump() for item in req.folders]
    preview = preview_scanned_folders(db, user, raw_items, req.recording_timezone)
    return {"items": preview, "schedule_timezone": user.timezone}



class FailUploadRequest(BaseModel):
    details: str = Field(default="", max_length=500)


@router.post(
    "/init",
    summary="Step 1: start an upload",
    description=(
        "Creates a history record and returns `record_id` and `upload_url`, where the browser sends the "
        "video directly."
    ),
)
def init_upload_endpoint(
    req: InitUploadRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        dt = datetime.strptime(req.lesson_date_str, "%d.%m.%Y %H:%M")
        date_for_title = dt.strftime("%d.%m.%Y")
    except ValueError:
        date_for_title = req.lesson_date_str.split()[0] if req.lesson_date_str else ""
    if not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", date_for_title):
        raise HTTPException(status_code=400, detail="Не вказано дату уроку — без неї не можна назвати відео на YouTube")

    creds, _ = get_valid_youtube_credentials(db, user)
    if not creds:
        raise HTTPException(
            status_code=400,
            detail="YouTube не підключено. Перейдіть у «Налаштування» та підключіть YouTube-акаунт.",
        )

    # "Курс/2 частина" typed into the course: the part goes to the suffix, the video to the course playlist
    course_name, part_suffix = split_course_part(req.course_name.strip(), req.part_suffix)
    youtube_title = f"{course_name}/{date_for_title}{part_suffix}"
    origin = request.headers.get("origin")

    rec = UploadRecord(
        user_id=user.id,
        folder_name=req.folder_name,
        recording_dt_iso=req.recording_dt_iso,
        lesson_date_str=req.lesson_date_str,
        timezone_used=req.timezone_used,
        course_name=course_name,
        part_suffix=part_suffix,
        lms_course_id=req.lms_course_id,
        thumbnail_id=usable_thumbnail_id(db, user, req.thumbnail_id),
        youtube_status="uploading",
        lms_status="pending",
        file_size_bytes=req.file_size_bytes,
        file_fingerprint=file_fingerprint(req.file_size_bytes, req.file_mtime_ms),
    )
    try:
        upload_url = init_resumable_upload(
            creds=creds,
            title=youtube_title,
            description=f"Lesson: {course_name}",
            file_size_bytes=req.file_size_bytes,
            mime_type=req.mime_type,
            origin=origin,
        )
    except Exception as exc:
        logger.warning("YouTube upload session failed: %s", exc)
        # kept in the history, so that a refusal (e.g. the daily limit) is also seen by the superadmin
        rec.youtube_status = "failed"
        rec.youtube_details = str(exc)
        db.add(rec)
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    rec.resumable_upload_url = upload_url
    db.add(rec)
    db.commit()
    db.refresh(rec)

    return {
        "record_id": rec.id,
        "upload_url": upload_url,
        "youtube_title": youtube_title,
    }


@router.put(
    "/{record_id}/chunk",
    summary="Step 2 (fallback): send a chunk through the server",
    description=(
        "For when YouTube cannot be reached directly. The body is raw bytes; the `Content-Range` header is "
        "required. An empty body with `bytes */TOTAL` asks how much has arrived."
    ),
)
async def upload_chunk_proxy(
    record_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Fallback when the direct browser -> YouTube PUT hits CORS restrictions: forwards one chunk to
    Google's resumable session. An empty body with "Content-Range: bytes */TOTAL" asks YouTube how
    many bytes it already has (used by the browser to resume after a network error).

    The endpoint is async only to read the request body; the slow HTTP call to YouTube runs in a
    worker thread so other teachers' requests are not blocked meanwhile.
    """
    rec = (
        db.query(UploadRecord)
        .filter(UploadRecord.id == record_id, UploadRecord.user_id == user.id)
        .first()
    )
    if not rec or not rec.resumable_upload_url:
        raise HTTPException(status_code=404, detail="Активну сесію завантаження не знайдено")
    resumable_url = rec.resumable_upload_url

    content_range = (request.headers.get("x-upload-content-range") or request.headers.get("content-range") or "").strip()
    if not CONTENT_RANGE_RE.match(content_range):
        raise HTTPException(status_code=400, detail="Відсутній або некоректний заголовок Content-Range")

    declared = int(request.headers.get("content-length") or 0)
    if declared > MAX_PROXY_CHUNK_BYTES:
        raise HTTPException(status_code=413, detail="Чанк завеликий")

    content_type = request.headers.get("content-type", "video/mp4")
    chunk_bytes = await request.body()

    try:
        http_status, completed_json, range_hdr = await run_in_threadpool(
            proxy_chunk_to_youtube,
            resumable_url=resumable_url,
            chunk_bytes=chunk_bytes,
            content_range=content_range,
            content_type=content_type,
        )
    except Exception as exc:
        # Don't mark the record failed here: the browser retries and may still succeed.
        logger.warning("YouTube chunk proxy failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if http_status in (200, 201) and completed_json:
        return {"status": "completed", "video_id": completed_json.get("id")}
    return {"status": "incomplete", "range": range_hdr}


@router.post(
    "/{record_id}/complete",
    summary="Step 3: finish an upload",
    description="Sets the cover, adds the video to a playlist and, if `sync_lms=true`, to the LMS lesson.",
)
def complete_upload_endpoint(
    record_id: int,
    req: CompleteUploadRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    rec = (
        db.query(UploadRecord)
        .filter(UploadRecord.id == record_id, UploadRecord.user_id == user.id)
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Запис завантаження не знайдено")

    vid = req.youtube_video_id.strip()
    if not YOUTUBE_VIDEO_ID_RE.match(vid):
        raise HTTPException(status_code=400, detail="Некоректний ID відео YouTube")
    rec.youtube_video_id = vid
    rec.youtube_url = f"https://youtu.be/{vid}"
    rec.youtube_status = "uploaded"
    rec.resumable_upload_url = None

    creds, _ = get_valid_youtube_credentials(db, user)
    if creds:
        post_info = apply_post_upload_actions(
            db=db,
            user=user,
            creds=creds,
            video_id=vid,
            course_name=rec.course_name,
            thumbnail_id=rec.thumbnail_id,
        )
        rec.youtube_details = post_info.get("details", "")

    if req.sync_lms:
        sync_single_upload_record(db, user, rec)
    else:
        rec.lms_status = "skipped"
        rec.lms_details = "Режим Тільки YouTube"

    db.commit()
    db.refresh(rec)
    topic_synced = try_autosync_topic_to_gradebook(db, user, rec) if req.sync_lms else False

    return {
        "record": serialize_record(rec),
        "lms_health": inspect_lms_token(user, verify_online=False, db=db),
        "gradebook_topic_synced": topic_synced,
    }


@router.post("/{record_id}/fail", summary="Report that an upload failed")
def fail_upload_endpoint(
    record_id: int,
    req: FailUploadRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Browser reports that the upload gave up after all retries."""
    rec = db.query(UploadRecord).filter(UploadRecord.id == record_id, UploadRecord.user_id == user.id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Запис завантаження не знайдено")
    if rec.youtube_status == "uploading":
        rec.youtube_status = "failed"
        rec.youtube_details = req.details[:500]
        db.commit()
    return {"record": serialize_record(rec)}


@router.get("/history", summary="Upload history")
def list_history(
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    records = (
        db.query(UploadRecord)
        .filter(UploadRecord.user_id == user.id)
        .order_by(UploadRecord.id.desc())
        .limit(limit)
        .all()
    )
    return {"records": [serialize_record(r) for r in records]}


@router.get(
    "/export-csv",
    summary="History as CSV",
    description="`kind`: `youtube` or `lms`.",
)
def export_history_csv(
    kind: str = Query(default="youtube"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    records = (
        db.query(UploadRecord)
        .filter(UploadRecord.user_id == user.id)
        .order_by(UploadRecord.id.desc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    if kind == "lms":
        writer.writerow(["Date", "Course", "Lesson Name", "Status", "Details"])
        for r in records:
            display = f"{r.course_name}{r.part_suffix}"
            writer.writerow(
                [r.lesson_date_str, display, r.lms_lesson_name or "", LMS_STATUS_LABELS.get(r.lms_status, r.lms_status), r.lms_details]
            )
        filename = "lms_report.csv"
    else:
        writer.writerow(["Date", "Course", "YouTube URL", "Status", "Details"])
        for r in records:
            display = f"{r.course_name}{r.part_suffix}"
            writer.writerow(
                [
                    r.lesson_date_str,
                    display,
                    r.youtube_url or "",
                    YOUTUBE_STATUS_LABELS.get(r.youtube_status, r.youtube_status),
                    r.youtube_details,
                ]
            )
        filename = "youtube_report.csv"

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete(
    "/{record_id}",
    summary="Delete a history record",
    description="The video stays on YouTube.",
)
def delete_record(
    record_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    rec = (
        db.query(UploadRecord)
        .filter(UploadRecord.id == record_id, UploadRecord.user_id == user.id)
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Запис не знайдено")
    db.delete(rec)
    db.commit()
    return {"deleted": True}


@router.delete(
    "",
    summary="Clear my whole history",
    description="**Deletes every record for good.** The videos stay on YouTube.",
)
def clear_all_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    db.query(UploadRecord).filter(UploadRecord.user_id == user.id).delete()
    db.commit()
    return {"cleared": True}
