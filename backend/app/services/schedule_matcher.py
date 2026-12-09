from __future__ import annotations

import logging
import os
import re
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import CourseAlias, ScheduleSlot, Thumbnail, UploadRecord, User

logger = logging.getLogger("videoitk.matcher")

DAYS_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def safe_zoneinfo(tz_name: str, fallback: str = "Europe/Kyiv") -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, Exception):
        return ZoneInfo(fallback)


def time_to_hhmm(t: time) -> str:
    return f"{t.hour:02d}:{t.minute:02d}"


def hhmm_to_time(hhmm: str) -> time:
    h, m = map(int, hhmm.strip().split(":")[:2])
    return time(hour=h, minute=m, second=0)


def convert_weekly_slot_tz(
    day_of_week: str,
    hhmm: str,
    from_tz_name: str,
    to_tz_name: str,
    reference: Optional[datetime] = None,
) -> Tuple[str, str]:
    """
    Convert a recurring weekly (day_of_week, HH:MM) from `from_tz_name` to `to_tz_name` for the week
    containing `reference` (default: now). Used for DISPLAY only — the offset is valid for that week.
    """
    if day_of_week not in DAYS_ORDER:
        return day_of_week, hhmm
    try:
        h, m = map(int, hhmm.split(":")[:2])
    except Exception:
        return day_of_week, hhmm

    from_tz = safe_zoneinfo(from_tz_name)
    to_tz = safe_zoneinfo(to_tz_name)

    ref = (reference or datetime.now(from_tz)).astimezone(from_tz)
    monday = (ref - timedelta(days=ref.weekday())).date()
    target_date = monday + timedelta(days=DAYS_ORDER.index(day_of_week))
    dt_from = datetime(target_date.year, target_date.month, target_date.day, h, m, tzinfo=from_tz)
    dt_to = dt_from.astimezone(to_tz)
    return dt_to.strftime("%A"), dt_to.strftime("%H:%M")


def parse_zoom_folder_datetime(folder_name: str, tz_name: str) -> Optional[datetime]:
    """
    Parse timestamp from Zoom local recording folder name, e.g.:
    '2026-11-10 18.00.00 Zoom Meeting' or '2026-11-10 18-00-00 ...'
    """
    base = os.path.basename(folder_name.strip().rstrip("/\\"))
    m = re.match(r"^(\d{4}-\d{2}-\d{2})\s+(\d{2})[.:-](\d{2})[.:-](\d{2})", base)
    if not m:
        return None
    dt_naive_str = f"{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4)}"
    try:
        naive = datetime.strptime(dt_naive_str, "%Y-%m-%d %H:%M:%S")
        return naive.replace(tzinfo=safe_zoneinfo(tz_name))
    except ValueError:
        return None


def _slot_occurrences_around(slot: ScheduleSlot, around: datetime, days: int = 2) -> List[datetime]:
    """Concrete start datetimes (aware, in the slot's own timezone) within ±`days` of `around`."""
    tz = safe_zoneinfo(slot.timezone or "Europe/Kyiv")
    local = around.astimezone(tz)
    if slot.day_of_week not in DAYS_ORDER:
        return []
    out: List[datetime] = []
    for delta in range(-days, days + 1):
        d = (local + timedelta(days=delta)).date()
        if d.strftime("%A") != slot.day_of_week:
            continue
        t = slot.start_time
        # Wall-clock time in the slot's zone; zoneinfo resolves the correct UTC offset for THAT date.
        out.append(datetime(d.year, d.month, d.day, t.hour, t.minute, tzinfo=tz))
    return out


MATCH_EARLY_MINUTES = 5
MATCH_LATE_MINUTES = 5


def find_slot_occurrence(
    rec_dt: datetime,
    slots: List[ScheduleSlot],
) -> Optional[Tuple[ScheduleSlot, datetime]]:
    """
    Finds the lesson a recording belongs to. Works on absolute instants, so it is correct across DST
    changes, across midnight and for slots defined in different timezones.

    A recording matches a lesson if it started between (start - 5 min) and (start + duration + 5 min),
    but never later than 5 min before the next lesson starts.
    """
    occurrences: List[Tuple[datetime, ScheduleSlot]] = []
    for s in slots:
        for occ in _slot_occurrences_around(s, rec_dt):
            occurrences.append((occ, s))
    occurrences.sort(key=lambda x: x[0])

    early = timedelta(minutes=MATCH_EARLY_MINUTES)
    late = timedelta(minutes=MATCH_LATE_MINUTES)
    for i, (occ, slot) in enumerate(occurrences):
        start = occ - early
        end = occ + timedelta(minutes=int(slot.duration_minutes or 50)) + late
        if i + 1 < len(occurrences):
            end = min(end, occurrences[i + 1][0] - early)
        if start <= rec_dt < end:
            return slot, occ
    return None


def match_datetime_to_slot(rec_dt: datetime, slots: List[ScheduleSlot]) -> Optional[ScheduleSlot]:
    found = find_slot_occurrence(rec_dt, slots)
    return found[0] if found else None


def preview_scanned_folders(
    db: Session,
    user: User,
    items: List[Dict[str, Any]],
    recording_timezone: str,
) -> List[Dict[str, Any]]:
    """
    Given folder metadata scanned in the teacher's browser (no video bytes sent!),
    match against live Google Calendar events (if enabled, catching one-off reschedules/substitutions)
    and teacher's weekly ScheduleSlots, compute Ч1/Ч2 suffixes, and check upload history.
    """
    slots = db.query(ScheduleSlot).filter(ScheduleSlot.user_id == user.id).all()
    existing_records = (
        db.query(UploadRecord)
        .filter(UploadRecord.user_id == user.id)
        .order_by(UploadRecord.id.desc())
        .all()
    )
    existing_by_folder: Dict[str, UploadRecord] = {}
    for r in existing_records:
        if r.folder_name not in existing_by_folder:
            existing_by_folder[r.folder_name] = r

    schedule_tz = user.timezone or "Europe/Kyiv"
    sorted_items = sorted(items, key=lambda x: x.get("folder_name", ""))

    # Pre-parse all recording timestamps so we can batch-fetch live Google Calendar events once
    rec_dts_by_idx: List[Optional[datetime]] = [
        parse_zoom_folder_datetime(it.get("folder_name", "").strip(), recording_timezone)
        for it in sorted_items
    ]
    valid_dts = [d for d in rec_dts_by_idx if d is not None]

    calendar_events: List[Dict[str, Any]] = []
    alias_by_key: Dict[str, CourseAlias] = {}
    alias_by_series: Dict[str, CourseAlias] = {}
    thumbs_dicts: List[Dict[str, Any]] = []
    teacher_surname = ""
    school_admin_email = ""

    from app.services.google_calendar_service import calendar_feature_enabled

    if user.google_calendar_sync_enabled and valid_dts and calendar_feature_enabled(user):
        try:
            from app.services.calendar_parser import extract_teacher_surname
            from app.services.google_calendar_service import (
                fetch_calendar_events,
                get_effective_calendar_admin_email,
                get_valid_calendar_credentials,
            )

            school_admin_email = get_effective_calendar_admin_email(db)
            creds = get_valid_calendar_credentials(user)
            if creds:
                max_dt = max(valid_dts) + timedelta(hours=6)
                min_dt = max(min(valid_dts) - timedelta(hours=4), max_dt - timedelta(days=60))
                calendar_events = fetch_calendar_events(
                    creds=creds,
                    calendar_id=user.google_calendar_id or "primary",
                    time_min=min_dt,
                    time_max=max_dt,
                )
                if calendar_events:
                    aliases = db.query(CourseAlias).filter(CourseAlias.user_id == user.id).all()
                    alias_by_key = {a.alias_key: a for a in aliases}
                    alias_by_series = {a.external_series_id: a for a in aliases if a.external_series_id}
                    thumbs = (
                        db.query(Thumbnail)
                        .filter(or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)))
                        .all()
                    )
                    thumbs_dicts = [{"id": t.id, "name": t.name} for t in thumbs]
                    teacher_surname = extract_teacher_surname(user.name, [s.course_name for s in slots])
        except Exception:
            logger.exception("Live Google Calendar lookup failed during preview; falling back to weekly slots")
            calendar_events = []

    parsed_entries: List[Dict[str, Any]] = []
    slot_groups: Dict[Tuple[str, str], List[int]] = {}

    for idx, item in enumerate(sorted_items):
        folder_name = item.get("folder_name", "").strip()
        mp4_filename = item.get("mp4_filename", "")
        size_bytes = int(item.get("size_bytes", 0) or 0)
        local_marker_vid = (item.get("marker_video_id") or "").strip()

        rec_dt = rec_dts_by_idx[idx]
        found = find_slot_occurrence(rec_dt, slots) if rec_dt else None
        matched_slot = found[0] if found else None

        cal_match: Optional[Dict[str, Any]] = None
        if rec_dt and calendar_events:
            from app.services.google_calendar_service import match_recording_to_live_calendar

            cal_match = match_recording_to_live_calendar(
                rec_dt=rec_dt,
                calendar_events=calendar_events,
                alias_by_key=alias_by_key,
                alias_by_series=alias_by_series,
                slots=slots,
                thumbnails=thumbs_dicts,
                teacher_surname=teacher_surname,
                school_admin_email=school_admin_email,
            )

        match_source: Optional[str] = None
        calendar_event_title: Optional[str] = None
        resolved_course_name = ""
        resolved_lms_id = ""
        resolved_thumb_id: Optional[int] = None
        resolved_slot_id: Optional[int] = None
        resolved_tz = schedule_tz

        if cal_match:
            sched_dt: Optional[datetime] = cal_match["sched_dt"]
            resolved_course_name = cal_match["course_name"]
            resolved_lms_id = cal_match["lms_course_id"]
            resolved_thumb_id = cal_match["thumbnail_id"]
            resolved_slot_id = cal_match["matched_slot_id"]
            resolved_tz = cal_match["timezone"]
            calendar_event_title = cal_match["event"]["summary"]

            # Backfill LMS ID / thumbnail if weekly slot at same time matches this exact course
            if matched_slot and matched_slot.course_name == resolved_course_name:
                resolved_lms_id = resolved_lms_id or matched_slot.lms_course_id
                resolved_thumb_id = resolved_thumb_id or matched_slot.thumbnail_id
                resolved_slot_id = resolved_slot_id or matched_slot.id
                match_source = "calendar"
            else:
                match_source = "calendar_rescheduled"
        elif found and matched_slot:
            sched_dt = found[1]
            resolved_course_name = matched_slot.course_name
            resolved_lms_id = matched_slot.lms_course_id
            resolved_thumb_id = matched_slot.thumbnail_id
            resolved_slot_id = matched_slot.id
            resolved_tz = matched_slot.timezone or schedule_tz
            match_source = "schedule"
        else:
            sched_dt = rec_dt.astimezone(safe_zoneinfo(schedule_tz)) if rec_dt else None

        if resolved_course_name and sched_dt:
            key = (sched_dt.strftime("%Y-%m-%d %H:%M"), resolved_course_name)
            slot_groups.setdefault(key, []).append(idx)

        parsed_entries.append(
            {
                "folder_name": folder_name,
                "mp4_filename": mp4_filename,
                "size_bytes": size_bytes,
                "local_marker_vid": local_marker_vid,
                "rec_dt": rec_dt,
                "sched_dt": sched_dt,
                "matched": bool(resolved_course_name),
                "matched_slot_id": resolved_slot_id,
                "course_name": resolved_course_name,
                "lms_course_id": resolved_lms_id,
                "thumbnail_id": resolved_thumb_id,
                "timezone_used": resolved_tz,
                "match_source": match_source,
                "calendar_event_title": calendar_event_title,
            }
        )

    part_suffix_by_idx: Dict[int, str] = {}
    for _, group_indices in slot_groups.items():
        if len(group_indices) > 1:
            for p_num, entry_idx in enumerate(group_indices, start=1):
                part_suffix_by_idx[entry_idx] = f" Ч{p_num}"
        elif len(group_indices) == 1:
            part_suffix_by_idx[group_indices[0]] = ""

    results: List[Dict[str, Any]] = []
    for idx, entry in enumerate(parsed_entries):
        rec_dt = entry["rec_dt"]
        sched_dt = entry["sched_dt"]
        part_suffix = part_suffix_by_idx.get(idx, "")
        folder_name = entry["folder_name"]

        prev = existing_by_folder.get(folder_name)
        marker_vid = entry["local_marker_vid"]

        already_yt_url: Optional[str] = None
        if marker_vid:
            already_yt_url = f"https://youtu.be/{marker_vid}"
        elif prev and prev.youtube_status in ("uploaded", "already_uploaded") and prev.youtube_url:
            already_yt_url = prev.youtube_url

        display_dt = sched_dt or rec_dt
        date_display = display_dt.strftime("%d.%m.%Y %H:%M") if display_dt else "Невідома дата"
        youtube_date_part = display_dt.strftime("%d.%m.%Y") if display_dt else ""

        course_name = entry["course_name"] or (prev.course_name if prev else "")
        lms_course_id = entry["lms_course_id"] or (prev.lms_course_id if prev and not entry["matched"] else "")
        thumbnail_id = entry["thumbnail_id"] if entry["matched"] else (prev.thumbnail_id if prev else None)
        youtube_title = f"{course_name}/{youtube_date_part}{part_suffix}" if course_name and youtube_date_part else ""

        timezone_used = entry["timezone_used"]

        if not entry["mp4_filename"]:
            status = "no_video"
        elif already_yt_url:
            status = "already_uploaded"
        elif entry["matched"]:
            status = "ready"
        else:
            status = "unmatched"

        results.append(
            {
                "folder_name": folder_name,
                "mp4_filename": entry["mp4_filename"],
                "size_bytes": entry["size_bytes"],
                "recording_dt_iso": rec_dt.isoformat() if rec_dt else "",
                "lesson_date_str": date_display,
                "timezone_used": timezone_used,
                "matched_slot_id": entry["matched_slot_id"],
                "course_name": course_name,
                "part_suffix": part_suffix,
                "youtube_title": youtube_title,
                "lms_course_id": lms_course_id,
                "thumbnail_id": thumbnail_id,
                "status": status,
                "already_youtube_url": already_yt_url,
                "lms_status": prev.lms_status if prev else None,
                "lms_details": prev.lms_details if prev else None,
                "record_id": prev.id if prev else None,
                "match_source": entry["match_source"],
                "calendar_event_title": entry["calendar_event_title"],
            }
        )

    return results


def import_schedule_json(
    db: Session,
    user: User,
    raw_schedule: Dict[str, Any],
    replace_existing: bool = False,
    source_timezone: Optional[str] = None,
) -> int:
    if replace_existing:
        db.query(ScheduleSlot).filter(ScheduleSlot.user_id == user.id).delete()
        db.flush()

    thumbs = (
        db.query(Thumbnail)
        .filter(or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)))
        .all()
    )
    thumb_by_name = {t.name.lower(): t for t in thumbs}
    thumb_by_stem = {Path(t.name).stem.lower(): t for t in thumbs}

    school_tz = settings.SCHOOL_TIMEZONE
    # schedule.json from the desktop app is in school (Ukrainian) time unless told otherwise
    origin_tz = getattr(safe_zoneinfo(source_timezone or school_tz, school_tz), "key", school_tz)
    count = 0

    for day, day_map in raw_schedule.items():
        if day not in DAYS_ORDER or not isinstance(day_map, dict):
            continue
        for time_str, val in day_map.items():
            if not re.match(r"^\d{1,2}:\d{2}$", str(time_str).strip()):
                continue
            parts = str(time_str).strip().split(":")
            norm_time = f"{int(parts[0]):02d}:{int(parts[1]):02d}"

            slot_day, slot_hhmm = convert_weekly_slot_tz(day, norm_time, origin_tz, school_tz)
            slot_time = hhmm_to_time(slot_hhmm)

            if isinstance(val, str):
                c_name = val.strip()
                lms_id = ""
                duration = 50
                color = "#3b82f6"
                t_name = ""
            elif isinstance(val, dict):
                c_name = str(val.get("name", "")).strip()
                lms_id = str(val.get("lms_course_id", "") or "").strip()
                try:
                    duration = min(max(int(val.get("duration", 50) or 50), 10), 360)
                except (TypeError, ValueError):
                    duration = 50
                color = str(val.get("color") or "#3b82f6")
                t_name = os.path.basename(str(val.get("thumbnail") or "").strip())
            else:
                continue

            if not c_name:
                continue

            matched_thumb = None
            if t_name:
                matched_thumb = thumb_by_name.get(t_name.lower()) or thumb_by_stem.get(Path(t_name).stem.lower())

            existing = (
                db.query(ScheduleSlot)
                .filter(
                    ScheduleSlot.user_id == user.id,
                    ScheduleSlot.day_of_week == slot_day,
                    ScheduleSlot.start_time == slot_time,
                )
                .first()
            )
            if existing:
                existing.course_name = c_name
                existing.lms_course_id = lms_id
                existing.duration_minutes = duration
                existing.color = color
                existing.timezone = school_tz
                if matched_thumb:
                    existing.thumbnail_id = matched_thumb.id
            else:
                db.add(
                    ScheduleSlot(
                        user_id=user.id,
                        day_of_week=slot_day,
                        start_time=slot_time,
                        timezone=school_tz,
                        duration_minutes=duration,
                        course_name=c_name,
                        lms_course_id=lms_id,
                        thumbnail_id=matched_thumb.id if matched_thumb else None,
                        color=color,
                    )
                )
            count += 1

    db.commit()
    return count


def export_schedule_json(db: Session, user: User) -> Dict[str, Any]:
    slots = (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.user_id == user.id)
        .order_by(ScheduleSlot.start_time.asc())
        .all()
    )
    # Exported in school time so export -> import round-trips regardless of where the teacher is
    school_tz = settings.SCHOOL_TIMEZONE
    out: Dict[str, Any] = {}
    for s in slots:
        local_day, local_time = convert_weekly_slot_tz(
            s.day_of_week,
            time_to_hhmm(s.start_time),
            s.timezone or school_tz,
            school_tz,
        )
        day_dict = out.setdefault(local_day, {})
        thumb_name = s.thumbnail.name if s.thumbnail else ""
        day_dict[local_time] = {
            "name": s.course_name,
            "thumbnail": thumb_name,
            "lms_course_id": s.lms_course_id,
            "duration": s.duration_minutes,
            "color": s.color,
        }
    return out
