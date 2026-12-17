from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import CourseAlias, ScheduleSlot, User
from app.services.calendar_parser import normalize_alias_key
from app.services.google_calendar_service import upsert_course_alias
from app.services.schedule_matcher import (
    DAYS_ORDER,
    convert_weekly_slot_tz,
    course_tabs,
    export_schedule_json,
    hhmm_to_time,
    import_schedule_json,
    safe_zoneinfo,
    set_slot_course,
    time_to_hhmm,
)
from app.services.thumbnail_service import usable_thumbnail_id

router = APIRouter(prefix="/api/schedule", tags=["schedule"])

MAX_SCHEDULE_FILE_BYTES = 1024 * 1024


class SlotPayload(BaseModel):
    day_of_week: str
    start_time: str
    input_timezone: Optional[str] = None  # timezone the teacher typed the time in (their current view)
    duration_minutes: int = Field(default=50, ge=10, le=360)
    course_name: str = Field(..., min_length=1, max_length=255)
    lms_course_id: str = Field(default="", max_length=64)
    thumbnail_id: Optional[int] = None
    color: str = Field(default="#3b82f6", max_length=32)
    # If another lesson already occupies this exact day/time: replace it (True) or return 409 (False)
    overwrite: bool = False
    # Words from a video file name the slot was created from ("Blender Pro3"): remembered as an alias of
    # the course, so future files named like that are matched to it.
    name_hint: str = Field(default="", max_length=255)
    # Google Sheets gradebook tab; None keeps the current one (or the one of the course's other slots)
    gradebook_sheet_tab: Optional[str] = Field(default=None, max_length=255)


def _normalize_day_time(day: str, start_time: str) -> tuple[str, str]:
    if day not in DAYS_ORDER:
        raise HTTPException(status_code=400, detail="Невірний день тижня")
    if not re.match(r"^\d{1,2}:\d{2}$", start_time.strip()):
        raise HTTPException(status_code=400, detail="Час має бути у форматі ГГ:ХХ")
    h, m = map(int, start_time.strip().split(":"))
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise HTTPException(status_code=400, detail="Некоректний час")
    return day, f"{h:02d}:{m:02d}"


def _tz_key(raw: Optional[str], fallback: str) -> str:
    return getattr(safe_zoneinfo(raw or fallback, fallback), "key", fallback)


def serialize_slot(s: ScheduleSlot, target_tz: str) -> Dict[str, Any]:
    slot_tz = s.timezone or settings.SCHOOL_TIMEZONE
    local_day, local_time = convert_weekly_slot_tz(s.day_of_week, time_to_hhmm(s.start_time), slot_tz, target_tz)
    return {
        "id": s.id,
        # In the requested (teacher's current) timezone, valid for the current week
        "day_of_week": local_day,
        "start_time": local_time,
        # Canonical lesson time (school time)
        "source_day_of_week": s.day_of_week,
        "source_start_time": time_to_hhmm(s.start_time),
        "source_timezone": slot_tz,
        "duration_minutes": s.duration_minutes,
        "course_name": s.course_name,
        "lms_course_id": s.lms_course_id,
        "thumbnail_id": s.thumbnail_id,
        "thumbnail_name": s.thumbnail.name if s.thumbnail else None,
        "color": s.color,
        "gradebook_sheet_tab": s.gradebook_sheet_tab or "",
    }


def _resolve_payload_time(payload: SlotPayload, user: User) -> tuple[str, Any, str]:
    """Teacher enters time in their current timezone -> stored as school wall-clock time."""
    day, norm_time = _normalize_day_time(payload.day_of_week, payload.start_time)
    input_tz = _tz_key(payload.input_timezone or user.timezone, settings.SCHOOL_TIMEZONE)
    school_tz = settings.SCHOOL_TIMEZONE
    slot_day, slot_hhmm = convert_weekly_slot_tz(day, norm_time, input_tz, school_tz)
    return slot_day, hhmm_to_time(slot_hhmm), school_tz


def _conflict_or_none(
    db: Session, user: User, day: str, start, exclude_id: Optional[int], overwrite: bool  # type: ignore[no-untyped-def]
) -> None:
    q = db.query(ScheduleSlot).filter(
        ScheduleSlot.user_id == user.id,
        ScheduleSlot.day_of_week == day,
        ScheduleSlot.start_time == start,
    )
    if exclude_id is not None:
        q = q.filter(ScheduleSlot.id != exclude_id)
    conflict = q.first()
    if not conflict:
        return
    if not overwrite:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "slot_conflict",
                "message": f"На цей час уже стоїть урок «{conflict.course_name}». Замінити його?",
                "conflict_slot_id": conflict.id,
                "conflict_course_name": conflict.course_name,
            },
        )
    db.delete(conflict)
    db.flush()


def _apply_payload(slot: ScheduleSlot, payload: SlotPayload, thumb_id: Optional[int]) -> None:
    slot.duration_minutes = payload.duration_minutes
    slot.course_name = payload.course_name.strip()
    slot.lms_course_id = payload.lms_course_id.strip()
    slot.thumbnail_id = thumb_id
    slot.color = payload.color
    if payload.gradebook_sheet_tab is not None:
        slot.gradebook_sheet_tab = payload.gradebook_sheet_tab.strip()


def _share_gradebook_tab(db: Session, user: User, slot: ScheduleSlot, payload: SlotPayload) -> None:
    """A tab chosen in the slot settings applies to every slot of the course (a 'пн+ср' group)."""
    if payload.gradebook_sheet_tab is None:
        return
    db.query(ScheduleSlot).filter(
        ScheduleSlot.user_id == user.id,
        ScheduleSlot.course_name == slot.course_name,
    ).update({ScheduleSlot.gradebook_sheet_tab: slot.gradebook_sheet_tab}, synchronize_session=False)


@router.get(
    "",
    summary="My schedule",
    description="Lessons are stored in school time; `tz` is the time zone to show them in.",
)
def list_schedule(
    tz: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    slots = (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.user_id == user.id)
        .order_by(ScheduleSlot.start_time.asc())
        .all()
    )
    teacher_tz = _tz_key(tz.strip() if tz and tz.strip() else user.timezone, user.timezone or settings.SCHOOL_TIMEZONE)

    seen_courses: Dict[str, Dict[str, Any]] = {}
    for s in slots:
        if s.course_name not in seen_courses:
            seen_courses[s.course_name] = {
                "course_name": s.course_name,
                "lms_course_id": s.lms_course_id,
                "thumbnail_id": s.thumbnail_id,
                "color": s.color,
            }
    aliases = (
        db.query(CourseAlias)
        .filter(CourseAlias.user_id == user.id, CourseAlias.is_ignored.is_(False), CourseAlias.course_name != "")
        .all()
    )
    for a in aliases:
        if a.course_name not in seen_courses:
            seen_courses[a.course_name] = {
                "course_name": a.course_name,
                "lms_course_id": a.lms_course_id,
                "thumbnail_id": a.thumbnail_id,
                "color": a.color,
            }
    return {
        "timezone": teacher_tz,
        "school_timezone": settings.SCHOOL_TIMEZONE,
        "slots": [serialize_slot(s, teacher_tz) for s in slots],
        "courses": list(seen_courses.values()),
    }


@router.post(
    "",
    summary="Add a lesson",
    description="If the time is taken, the answer is 409; `overwrite=true` replaces the existing lesson.",
)
def create_slot(
    payload: SlotPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    slot_day, slot_time, slot_tz = _resolve_payload_time(payload, user)
    thumb_id = usable_thumbnail_id(db, user, payload.thumbnail_id)
    tabs = course_tabs(db, user)
    _conflict_or_none(db, user, slot_day, slot_time, exclude_id=None, overwrite=payload.overwrite)

    slot = ScheduleSlot(user_id=user.id, day_of_week=slot_day, start_time=slot_time, timezone=slot_tz)
    _apply_payload(slot, payload, thumb_id)
    if payload.gradebook_sheet_tab is None:  # an explicit "" unbinds the course
        slot.gradebook_sheet_tab = tabs.get(slot.course_name, "")
    db.add(slot)
    db.flush()
    _share_gradebook_tab(db, user, slot, payload)
    _remember_name_hint(db, user, payload, thumb_id)
    db.commit()
    db.refresh(slot)
    return {"slot": serialize_slot(slot, _tz_key(payload.input_timezone or user.timezone, settings.SCHOOL_TIMEZONE))}


def _remember_name_hint(db: Session, user: User, payload: SlotPayload, thumb_id: Optional[int]) -> None:
    hint = payload.name_hint.strip()
    course = payload.course_name.strip()
    if not hint or normalize_alias_key(hint) == normalize_alias_key(course):
        return
    existing = (
        db.query(CourseAlias)
        .filter(CourseAlias.user_id == user.id, CourseAlias.alias_key == normalize_alias_key(hint))
        .first()
    )
    if existing and existing.is_ignored:
        return  # the teacher explicitly ignores this title in calendar sync
    upsert_course_alias(
        db=db,
        user=user,
        raw_title=hint,
        is_ignored=False,
        course_name=course,
        lms_course_id=payload.lms_course_id,
        thumbnail_id=thumb_id,
        color=payload.color,
    )


@router.put("/{slot_id}", summary="Change a lesson")
def update_slot(
    slot_id: int,
    payload: SlotPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id, ScheduleSlot.user_id == user.id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Урок у розкладі не знайдено")

    tabs = course_tabs(db, user)
    slot_day, slot_time, slot_tz = _resolve_payload_time(payload, user)
    if slot_day != slot.day_of_week or slot_time != slot.start_time:
        _conflict_or_none(db, user, slot_day, slot_time, exclude_id=slot.id, overwrite=payload.overwrite)

    slot.day_of_week = slot_day
    slot.start_time = slot_time
    slot.timezone = slot_tz
    set_slot_course(slot, payload.course_name.strip(), tabs, keep_tab_for_new_course=True)
    _apply_payload(slot, payload, usable_thumbnail_id(db, user, payload.thumbnail_id))
    db.flush()
    _share_gradebook_tab(db, user, slot, payload)
    db.commit()
    db.refresh(slot)
    return {"slot": serialize_slot(slot, _tz_key(payload.input_timezone or user.timezone, settings.SCHOOL_TIMEZONE))}


@router.delete("/{slot_id}", summary="Delete a lesson")
def delete_slot(
    slot_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id, ScheduleSlot.user_id == user.id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Урок не знайдено")
    db.delete(slot)
    db.commit()
    return {"deleted": True}


@router.post(
    "/import",
    summary="Import a schedule from JSON",
    description="`replace=true` clears the current schedule first. Up to 1 MB.",
)
def import_schedule_endpoint(
    file: UploadFile = File(...),
    replace: bool = Query(default=False),
    timezone: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    raw_bytes = file.file.read(MAX_SCHEDULE_FILE_BYTES + 1)
    if len(raw_bytes) > MAX_SCHEDULE_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Файл розкладу завеликий (максимум 1 МБ)")
    try:
        raw = json.loads(raw_bytes.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Файл не є валідним JSON") from None

    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="Очікується словник розкладу по днях тижня")

    imported_count = import_schedule_json(db, user, raw, replace_existing=replace, source_timezone=timezone)
    return {"imported": imported_count}


@router.get("/export", summary="Export the schedule to JSON")
def export_schedule_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return export_schedule_json(db, user)
