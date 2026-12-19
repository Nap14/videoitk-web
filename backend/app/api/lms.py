from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, is_admin
from app.models.entities import ScheduleSlot, UploadRecord, User
from app.services.google_sheets_service import try_autosync_topic_to_gradebook
from app.services.lms_service import (
    SendPulseLmsClient,
    clean_lms_token,
    get_effective_school_id,
    get_school_settings,
    inspect_lms_token,
)
from app.services.schedule_matcher import find_slot_occurrence, safe_zoneinfo

MAX_CSV_BYTES = 5 * 1024 * 1024

router = APIRouter(prefix="/api/lms", tags=["lms"])


class UpdateLmsTokenRequest(BaseModel):
    lms_token: str
    lms_school_id: Optional[str] = None
    verify_online: bool = True


def _get_sample_course_id(db: Session, user_id: int) -> str:
    slot = (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.user_id == user_id, ScheduleSlot.lms_course_id != "")
        .first()
    )
    return slot.lms_course_id if slot else ""


@router.get(
    "/status",
    summary="State of the LMS token",
    description="`verify=true` checks the token with a request to SendPulse.",
)
def get_lms_status(
    verify: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if verify and user.lms_token:
        sample_cid = _get_sample_course_id(db, user.id)
        client = SendPulseLmsClient(user.lms_token)
        ok, err = client.ping_token(get_effective_school_id(db, user), sample_cid)
        user.lms_last_api_ok = ok
        user.lms_last_checked_at = datetime.now(timezone.utc)
        user.lms_last_error = err
        db.commit()
        db.refresh(user)

    return inspect_lms_token(user, verify_online=False, db=db)


@router.put(
    "/token",
    summary="Save the LMS token",
    description="Stored encrypted. The school's ID can be changed only by an admin.",
)
def update_lms_token(
    req: UpdateLmsTokenRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    user.lms_token = clean_lms_token(req.lms_token)
    if req.lms_school_id is not None:
        new_sid = req.lms_school_id.strip()
        if new_sid != get_effective_school_id(db, user):
            if not is_admin(user):
                raise HTTPException(
                    status_code=403,
                    detail="Змінювати LMS School ID школи може лише адміністратор",
                )
            ss = get_school_settings(db)
            ss.lms_school_id = new_sid
            ss.updated_by_user_id = user.id

    user.lms_token_updated_at = datetime.now(timezone.utc)
    user.lms_last_api_ok = None
    user.lms_last_error = ""

    if req.verify_online and user.lms_token:
        sample_cid = _get_sample_course_id(db, user.id)
        client = SendPulseLmsClient(user.lms_token)
        ok, err = client.ping_token(get_effective_school_id(db, user), sample_cid)
        user.lms_last_api_ok = ok
        user.lms_last_checked_at = datetime.now(timezone.utc)
        user.lms_last_error = err

    db.commit()
    db.refresh(user)
    return inspect_lms_token(user, verify_online=False, db=db)


@router.get(
    "/courses",
    summary="The teacher's SendPulse courses",
    description="A token problem comes in the `error` field, not as an error code.",
)
def list_lms_courses(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Fetches all courses from SendPulse Edu LMS for autocomplete & Google Calendar course matching."""
    school_id = get_effective_school_id(db, user)
    if not user.lms_token:
        return {"courses": [], "error": "Спочатку додайте токен SendPulse LMS у налаштуваннях"}
    if not school_id:
        return {"courses": [], "error": "Не вказано LMS School ID школи"}

    client = SendPulseLmsClient(user.lms_token)
    courses, err = client.list_courses(school_id)
    if err and "401/403" in err:
        user.lms_last_api_ok = False
        user.lms_last_error = err
        user.lms_last_checked_at = datetime.now(timezone.utc)
        db.commit()
    elif not err:
        user.lms_last_api_ok = True
        user.lms_last_error = ""
        user.lms_last_checked_at = datetime.now(timezone.utc)
        db.commit()

    return {
        "courses": courses,
        "error": err,
        "lms_health": inspect_lms_token(user, verify_online=False, db=db),
    }


def sync_single_upload_record(
    db: Session, user: User, rec: UploadRecord, lesson_id: Optional[int] = None
) -> UploadRecord:
    if not rec.youtube_url:
        rec.lms_status = "skipped"
        rec.lms_details = "Немає посилання на YouTube"
        db.commit()
        return rec

    if not rec.lms_course_id:
        rec.lms_status = "skipped"
        rec.lms_details = "Не вказано LMS Course ID"
        db.commit()
        return rec

    dt: Optional[datetime] = None
    # "dd.mm.YYYY" alone comes from a video file named only with a date; LMS lessons need just the date
    for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%Y"):
        try:
            dt = datetime.strptime(rec.lesson_date_str.strip(), fmt)
            break
        except ValueError:
            continue
    if dt is None:
        rec.lms_status = "failed"
        rec.lms_details = f"Некоректний формат дати уроку: {rec.lesson_date_str}"
        db.commit()
        return rec

    client = SendPulseLmsClient(user.lms_token)
    st, lesson_name, details = client.sync_video(
        school_id=get_effective_school_id(db, user),
        course_id=rec.lms_course_id,
        lesson_date=dt,
        video_url=rec.youtube_url,
        lesson_id=lesson_id,
    )
    rec.lms_status = st
    rec.lms_lesson_name = lesson_name
    rec.lms_details = details
    rec.resolved_problem = None

    if st == "auth_error":
        user.lms_last_api_ok = False
        user.lms_last_error = details
    elif st == "synced":
        user.lms_last_api_ok = True
        user.lms_last_error = ""
    user.lms_last_checked_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(rec)
    return rec


class SyncRecordRequest(BaseModel):
    lesson_id: Optional[int] = None


def _own_record(db: Session, user: User, record_id: int) -> UploadRecord:
    rec = (
        db.query(UploadRecord)
        .filter(UploadRecord.id == record_id, UploadRecord.user_id == user.id)
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Запис не знайдено")
    return rec


@router.get(
    "/sync-record/{record_id}/lessons",
    summary="Lessons of the record's LMS course",
    description="To pick the lesson by hand when none has the lesson date in its name.",
)
def list_record_lessons(
    record_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    rec = _own_record(db, user, record_id)
    if not rec.lms_course_id:
        raise HTTPException(status_code=400, detail="Для цього запису не вказано курс LMS")
    if not user.lms_token:
        raise HTTPException(status_code=400, detail="Спочатку додайте токен SendPulse LMS у налаштуваннях")
    school_id = get_effective_school_id(db, user)
    if not school_id:
        raise HTTPException(status_code=400, detail="Не вказано LMS School ID школи")
    try:
        lessons = SendPulseLmsClient(user.lms_token).list_lessons(school_id, rec.lms_course_id)
    except RuntimeError as exc:
        if "LMS_AUTH_ERROR" in str(exc):
            raise HTTPException(status_code=400, detail="Токен LMS стух (401/403): оновіть його в налаштуваннях") from exc
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        "course_id": rec.lms_course_id,
        "lessons": [
            {"id": les["id"], "name": str(les.get("name") or ""), "section": les["section"]} for les in lessons
        ],
    }


@router.post(
    "/sync-record/{record_id}",
    summary="Add a video to its LMS lesson",
    description=(
        "For one history record. The lesson is found by the date in its name, or give `lesson_id` "
        "to use a lesson picked by hand. The result is in `lms_status` and `lms_details`."
    ),
)
def sync_record_endpoint(
    record_id: int,
    req: Optional[SyncRecordRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    rec = _own_record(db, user, record_id)
    updated = sync_single_upload_record(db, user, rec, lesson_id=req.lesson_id if req else None)
    topic_synced = try_autosync_topic_to_gradebook(db, user, updated)
    return {
        "record_id": updated.id,
        "lms_status": updated.lms_status,
        "lms_lesson_name": updated.lms_lesson_name,
        "lms_details": updated.lms_details,
        "gradebook_topic_synced": topic_synced,
        "lms_health": inspect_lms_token(user, verify_online=False, db=db),
    }


@router.post(
    "/retry-pending",
    summary="Sync everything missing from the LMS",
    description="Stops if the LMS token is not valid.",
)
def retry_all_pending_lms(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    pending = (
        db.query(UploadRecord)
        .filter(
            UploadRecord.user_id == user.id,
            UploadRecord.youtube_url.isnot(None),
            UploadRecord.lms_status.in_(["pending", "failed", "auth_error"]),
        )
        .order_by(UploadRecord.id.asc())
        .all()
    )
    synced_count = 0
    failed_count = 0
    topics_synced = 0
    for rec in pending:
        sync_single_upload_record(db, user, rec)
        if rec.lms_status == "synced":
            synced_count += 1
            topics_synced += try_autosync_topic_to_gradebook(db, user, rec)
        else:
            failed_count += 1
            if rec.lms_status == "auth_error":
                break

    return {
        "processed": len(pending),
        "synced": synced_count,
        "gradebook_topics_synced": topics_synced,
        "failed": failed_count,
        "lms_health": inspect_lms_token(user, verify_online=False, db=db),
    }


@router.post(
    "/sync-csv",
    summary="Sync the LMS from a CSV report",
    description=(
        "Columns: Date (`dd.mm.YYYY HH:MM` in school time), Course, YouTube URL. The same file sent again "
        "makes no duplicates. Up to 5 MB."
    ),
)
def sync_from_youtube_csv(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Mode 3 compatibility: sync LMS lessons from an uploaded YouTube CSV report
    (columns: Date "dd.mm.YYYY HH:MM" in school time, Course, YouTube URL).
    Re-uploading the same CSV reuses existing history rows instead of duplicating them.
    """
    raw_bytes = file.file.read(MAX_CSV_BYTES + 1)
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail="CSV файл завеликий (максимум 5 МБ)")
    raw = raw_bytes.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(raw)))
    if len(rows) <= 1:
        raise HTTPException(status_code=400, detail="CSV файл порожній або не містить рядків")

    slots = db.query(ScheduleSlot).filter(ScheduleSlot.user_id == user.id).all()
    sched_tz = settings.SCHOOL_TIMEZONE
    results: List[Dict[str, Any]] = []

    for row in rows[1:]:
        if len(row) < 3:
            continue
        date_str, course_label, yt_url = row[0].strip(), row[1].strip(), row[2].strip()
        if not yt_url:
            continue
        try:
            dt = datetime.strptime(date_str, "%d.%m.%Y %H:%M").replace(tzinfo=safe_zoneinfo(sched_tz))
        except ValueError:
            results.append({"date": date_str, "course": course_label, "status": "skipped", "details": "Невірна дата"})
            continue

        found = find_slot_occurrence(dt, slots)
        lms_cid = found[0].lms_course_id if found else ""

        rec = (
            db.query(UploadRecord)
            .filter(UploadRecord.user_id == user.id, UploadRecord.youtube_url == yt_url)
            .order_by(UploadRecord.id.desc())
            .first()
        )
        if rec and rec.lms_status == "synced":
            results.append(
                {
                    "id": rec.id,
                    "date": date_str,
                    "course": course_label,
                    "lms_lesson_name": rec.lms_lesson_name,
                    "status": "synced",
                    "details": "Вже синхронізовано раніше",
                }
            )
            continue
        if rec is None:
            rec = UploadRecord(
                user_id=user.id,
                folder_name=f"CSV Import ({date_str})",
                recording_dt_iso=dt.isoformat(),
                lesson_date_str=date_str,
                timezone_used=sched_tz,
                course_name=course_label,
                youtube_url=yt_url,
                youtube_status="already_uploaded",
                lms_status="pending",
            )
            db.add(rec)
        if lms_cid:
            rec.lms_course_id = lms_cid
        db.commit()
        db.refresh(rec)

        sync_single_upload_record(db, user, rec)
        results.append(
            {
                "id": rec.id,
                "date": date_str,
                "course": course_label,
                "lms_lesson_name": rec.lms_lesson_name,
                "status": rec.lms_status,
                "details": rec.lms_details,
            }
        )
        if rec.lms_status == "auth_error":
            break

    return {"results": results, "lms_health": inspect_lms_token(user, verify_online=False, db=db)}
