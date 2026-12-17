"""Uploads that went wrong and still need somebody's attention, read from the upload records (nothing extra is stored).

A problem leaves the list by itself when the LMS sync succeeds or the same file gets uploaded after all. The rest
(e.g. a cover added by hand in YouTube Studio) the superadmin marks as solved.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from app.models.entities import UploadRecord, User
from app.services.error_guide_service import all_guides, find_guide, serialize_guide

PROBLEM_DAYS = 14
STUCK_AFTER = timedelta(hours=3)
ON_YOUTUBE = ("uploaded", "already_uploaded")


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt  # SQLite returns UTC without the offset


def _file_keys(r: UploadRecord) -> List[Tuple[Any, ...]]:
    """Two records with a common key are tries of the same video."""
    keys: List[Tuple[Any, ...]] = [(r.user_id, "lesson", r.course_name, r.part_suffix, r.lesson_date_str)]
    if r.file_fingerprint:
        keys.append((r.user_id, "file", r.file_fingerprint))
    return keys


def _problem(r: UploadRecord, now: datetime) -> Optional[Dict[str, str]]:
    if r.youtube_status == "failed":
        return {"kind": "youtube", "details": r.youtube_details or "Причину не записано"}
    if r.youtube_status == "uploading" and now - _aware(r.updated_at) > STUCK_AFTER:
        return {"kind": "youtube", "details": "Завантаження почалося, але не завершилося: мабуть, закрили вкладку або зник інтернет"}
    if r.youtube_status in ON_YOUTUBE and r.lms_status in ("failed", "auth_error"):
        return {"kind": "lms", "details": r.lms_details or "Причину не записано"}
    if r.youtube_status in ON_YOUTUBE and "помилка " in r.youtube_details:
        return {"kind": "channel", "details": r.youtube_details}
    return None


def list_problems(db: Session) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    rows = (
        db.query(UploadRecord, User.name)
        .join(User, User.id == UploadRecord.user_id)
        .filter(UploadRecord.created_at >= now - timedelta(days=PROBLEM_DAYS))
        .order_by(UploadRecord.id.desc())
        .all()
    )
    uploaded: Set[Tuple[Any, ...]] = set()
    synced: Set[Tuple[Any, ...]] = set()
    for r, _ in rows:
        if r.youtube_status in ON_YOUTUBE:
            uploaded.update(_file_keys(r))
            if r.lms_status == "synced":
                synced.update(_file_keys(r))

    guides = all_guides(db)
    out: List[Dict[str, Any]] = []
    listed: Set[Tuple[Any, ...]] = set()  # failed tries of one video: only the newest
    for r, teacher in rows:
        problem = _problem(r, now)
        if problem is None:
            continue
        keys = _file_keys(r)
        if problem["kind"] == "youtube":
            if any(k in uploaded or k in listed for k in keys):
                continue
            listed.update(keys)  # a solved try also hides the older ones
        elif problem["kind"] == "lms" and any(k in synced for k in keys):
            continue
        if r.resolved_problem == problem["details"]:
            continue
        guide = find_guide(guides, problem["details"])
        out.append(
            {
                "id": r.id,
                "teacher": teacher,
                "course": f"{r.course_name}{r.part_suffix}",
                "lesson_date": r.lesson_date_str,
                "lesson_name": r.lms_lesson_name,
                "youtube_url": r.youtube_url,
                "happened_at": _aware(r.updated_at).isoformat(),
                "guide": serialize_guide(guide) if guide else None,
                **problem,
            }
        )
    return out


def set_resolved(db: Session, record_id: int, resolved: bool) -> bool:
    """False if there is no such record or nothing is wrong with it."""
    rec = db.get(UploadRecord, record_id)
    problem = _problem(rec, datetime.now(timezone.utc)) if rec else None
    if problem is None:
        return False
    db.query(UploadRecord).filter(UploadRecord.id == record_id).update(
        {
            "resolved_problem": problem["details"] if resolved else None,
            "updated_at": UploadRecord.updated_at,  # keep: it says when the upload itself last changed
        }
    )
    db.commit()
    return True
