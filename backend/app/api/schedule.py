from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import ScheduleSlot, Thumbnail, User
from app.services.schedule_matcher import (
    DAYS_ORDER,
    convert_weekly_slot_tz,
    export_schedule_json,
    hhmm_to_time,
    import_schedule_json,
    safe_zoneinfo,
    time_to_hhmm,
)

router = APIRouter(prefix="/api/schedule", tags=["schedule"])


class SlotPayload(BaseModel):
    day_of_week: str
    start_time: str
    input_timezone: Optional[str] = None  # e.g. 'Europe/Kyiv' or teacher's local timezone
    duration_minutes: int = Field(default=50, ge=10, le=360)
    course_name: str = Field(..., min_length=1, max_length=255)
    lms_course_id: str = Field(default="", max_length=64)
    thumbnail_id: Optional[int] = None
    color: str = Field(default="#3b82f6", max_length=32)


def _normalize_day_time(day: str, start_time: str) -> tuple[str, str]:
    if day not in DAYS_ORDER:
        raise HTTPException(status_code=400, detail="Невірний день тижня")
    if not re.match(r"^\d{1,2}:\d{2}$", start_time.strip()):
        raise HTTPException(status_code=400, detail="Час має бути у форматі ГГ:ХХ")
    h, m = map(int, start_time.strip().split(":"))
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise HTTPException(status_code=400, detail="Некоректний час")
    return day, f"{h:02d}:{m:02d}"


def serialize_slot(s: ScheduleSlot, target_tz: str = "Europe/Kyiv") -> Dict[str, Any]:
    local_day, local_time = convert_weekly_slot_tz(
        s.day_of_week_utc,
        time_to_hhmm(s.start_time_utc),
        "UTC",
        target_tz,
    )
    return {
        "id": s.id,
        "day_of_week": local_day,
        "start_time": local_time,
        "day_of_week_utc": s.day_of_week_utc,
        "start_time_utc": time_to_hhmm(s.start_time_utc),
        "source_timezone": s.source_timezone,
        "duration_minutes": s.duration_minutes,
        "course_name": s.course_name,
        "lms_course_id": s.lms_course_id,
        "thumbnail_id": s.thumbnail_id,
        "thumbnail_name": s.thumbnail.name if s.thumbnail else None,
        "color": s.color,
    }


@router.get("")
def list_schedule(
    tz: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    slots = (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.user_id == user.id)
        .order_by(ScheduleSlot.start_time_utc.asc())
        .all()
    )
    raw_tz = tz.strip() if tz and tz.strip() else (user.timezone or "Europe/Kyiv")
    tz_obj = safe_zoneinfo(raw_tz, user.timezone or "Europe/Kyiv")
    teacher_tz = getattr(tz_obj, "key", raw_tz)

    seen_courses: Dict[str, Dict[str, Any]] = {}
    for s in slots:
        if s.course_name not in seen_courses:
            seen_courses[s.course_name] = {
                "course_name": s.course_name,
                "lms_course_id": s.lms_course_id,
                "thumbnail_id": s.thumbnail_id,
                "color": s.color,
            }
    return {
        "timezone": teacher_tz,
        "slots": [serialize_slot(s, teacher_tz) for s in slots],
        "courses": list(seen_courses.values()),
    }


@router.post("")
def upsert_slot(
    payload: SlotPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    day, norm_time = _normalize_day_time(payload.day_of_week, payload.start_time)
    origin_raw = payload.input_timezone or user.timezone or "Europe/Kyiv"
    origin_tz = getattr(safe_zoneinfo(origin_raw, user.timezone or "Europe/Kyiv"), "key", "Europe/Kyiv")

    utc_day, utc_hhmm = convert_weekly_slot_tz(day, norm_time, origin_tz, "UTC")
    utc_time_obj = hhmm_to_time(utc_hhmm)

    thumb_id = payload.thumbnail_id
    if thumb_id is not None:
        thumb = (
            db.query(Thumbnail)
            .filter(
                Thumbnail.id == thumb_id,
                or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)),
            )
            .first()
        )
        if not thumb:
            thumb_id = None

    existing = (
        db.query(ScheduleSlot)
        .filter(
            ScheduleSlot.user_id == user.id,
            ScheduleSlot.day_of_week_utc == utc_day,
            ScheduleSlot.start_time_utc == utc_time_obj,
        )
        .first()
    )
    if existing:
        existing.course_name = payload.course_name.strip()
        existing.lms_course_id = payload.lms_course_id.strip()
        existing.duration_minutes = payload.duration_minutes
        existing.thumbnail_id = thumb_id
        existing.source_timezone = origin_tz
        existing.color = payload.color
        slot = existing
    else:
        slot = ScheduleSlot(
            user_id=user.id,
            day_of_week_utc=utc_day,
            start_time_utc=utc_time_obj,
            source_timezone=origin_tz,
            duration_minutes=payload.duration_minutes,
            course_name=payload.course_name.strip(),
            lms_course_id=payload.lms_course_id.strip(),
            thumbnail_id=thumb_id,
            color=payload.color,
        )
        db.add(slot)

    db.commit()
    db.refresh(slot)
    return {"slot": serialize_slot(slot, user.timezone or "Europe/Kyiv")}


@router.put("/{slot_id}")
def update_slot(
    slot_id: int,
    payload: SlotPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot_id, ScheduleSlot.user_id == user.id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Урок у розкладі не знайдено")

    day, norm_time = _normalize_day_time(payload.day_of_week, payload.start_time)
    origin_raw = payload.input_timezone or user.timezone or "Europe/Kyiv"
    origin_tz = getattr(safe_zoneinfo(origin_raw, user.timezone or "Europe/Kyiv"), "key", "Europe/Kyiv")

    utc_day, utc_hhmm = convert_weekly_slot_tz(day, norm_time, origin_tz, "UTC")
    utc_time_obj = hhmm_to_time(utc_hhmm)

    if utc_day != slot.day_of_week_utc or utc_time_obj != slot.start_time_utc:
        conflict = (
            db.query(ScheduleSlot)
            .filter(
                ScheduleSlot.user_id == user.id,
                ScheduleSlot.day_of_week_utc == utc_day,
                ScheduleSlot.start_time_utc == utc_time_obj,
                ScheduleSlot.id != slot.id,
            )
            .first()
        )
        if conflict:
            db.delete(conflict)
            db.flush()

    thumb_id = payload.thumbnail_id
    if thumb_id is not None:
        thumb = (
            db.query(Thumbnail)
            .filter(
                Thumbnail.id == thumb_id,
                or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)),
            )
            .first()
        )
        if not thumb:
            thumb_id = None

    slot.day_of_week_utc = utc_day
    slot.start_time_utc = utc_time_obj
    slot.source_timezone = origin_tz
    slot.duration_minutes = payload.duration_minutes
    slot.course_name = payload.course_name.strip()
    slot.lms_course_id = payload.lms_course_id.strip()
    slot.thumbnail_id = thumb_id
    slot.color = payload.color

    db.commit()
    db.refresh(slot)
    return {"slot": serialize_slot(slot, user.timezone or "Europe/Kyiv")}


@router.delete("/{slot_id}")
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


@router.post("/import")
async def import_schedule_endpoint(
    file: UploadFile = File(...),
    replace: bool = Query(default=False),
    timezone: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        raw = json.loads((await file.read()).decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Файл не є валідним JSON")

    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="Очікується словник розкладу по днях тижня")

    imported_count = import_schedule_json(
        db,
        user,
        raw,
        replace_existing=replace,
        source_timezone=timezone,
    )
    return {"imported": imported_count}


@router.get("/export")
def export_schedule_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return export_schedule_json(db, user)
