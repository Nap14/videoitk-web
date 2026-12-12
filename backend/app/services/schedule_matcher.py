from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import date, datetime, time, timedelta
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


# Teacher-named files: "07.12.26 Blender Pro3.mp4", "08.12.26Blender Pro2.mp4", "07.12.2026 18.00 Unity.mp4"
_DMY_RE = re.compile(
    r"^(\d{1,2})[.\-_/](\d{1,2})[.\-_/](\d{4}|\d{2})(?!\d)"
    r"(?:[\s_]*(\d{1,2})[.:\-](\d{2})(?:[.:\-](\d{2}))?(?=[\s_]|$))?"
)
# "2026-12-07 Blender.mp4" / "2026-12-07 18.00 Blender.mp4" (Zoom's own "... 18.00.00 ..." handled above)
_YMD_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?!\d)"
    r"(?:[\s_]*(\d{1,2})[.:\-](\d{2})(?:[.:\-](\d{2}))?(?=[\s_]|$))?"
)
_VIDEO_EXT_RE = re.compile(r"\.(mp4|m4v|mov|mkv|webm)$", re.IGNORECASE)


class RecordingName:
    """What a Zoom folder / video file name tells about the lesson."""

    def __init__(self, rec_dt: Optional[datetime], rec_date: Optional[date], hint: str) -> None:
        self.rec_dt = rec_dt  # exact start (timezone-aware) when the name has a time
        self.rec_date = rec_date  # calendar date when the name has only a date
        self.hint = hint  # course / group words left after the date, e.g. "Blender Pro3"


def _clean_hint(rest: str) -> str:
    hint = re.sub(r"[\s_]+", " ", rest).strip(" -_.,")
    # part markers of one lesson ("Roblox Ч2", "Roblox (2)", "Roblox part 2") are not part of the course
    hint = re.sub(r"[\s\-_]*(\(\d{1,2}\)|(ч|част(ина)?|part|pt)\.?\s*\d{1,2})$", "", hint, flags=re.IGNORECASE)
    hint = hint.strip(" -_.,()[]")
    low = hint.lower()
    # Zoom's default topics ("Teacher's Zoom Meeting", "Teacher's Personal Meeting Room",
    # "Персональна конференція ...") and raw file names ("video1360282743") say nothing about the course
    if (
        not hint
        or re.search(r"zoom|meeting|конференц|зустріч|personal room", low)
        or re.fullmatch(r"(video|audio|gmt)?[\d_ ]*", low)
    ):
        return ""
    return hint[:120]


def parse_recording_name(name: str, tz_name: str) -> RecordingName:
    base = _VIDEO_EXT_RE.sub("", os.path.basename(name.strip().rstrip("/\\")))
    zoom = re.match(r"^(\d{4}-\d{2}-\d{2})\s+(\d{2})[.:-](\d{2})[.:-](\d{2})", base)
    if zoom:
        return RecordingName(parse_zoom_folder_datetime(base, tz_name), None, _clean_hint(base[zoom.end():]))

    m = _DMY_RE.match(base)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if year < 100:
            year += 2000
    else:
        m = _YMD_RE.match(base)
        if not m:
            return RecordingName(None, None, "")
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        d = date(year, month, day)
    except ValueError:
        return RecordingName(None, None, "")
    if not 2020 <= d.year <= 2100:
        # "1.10.2 Unity.mp4" is a version number, not 1 October 2002
        return RecordingName(None, None, "")

    hint = _clean_hint(base[m.end():])
    if m.group(4) is not None:
        hh, mm = int(m.group(4)), int(m.group(5))
        if hh <= 23 and mm <= 59:
            rec_dt = datetime(d.year, d.month, d.day, hh, mm, tzinfo=safe_zoneinfo(tz_name))
            return RecordingName(rec_dt, None, hint)
        # "07.12.26 1.05 ..." was not a time after all
        hint = _clean_hint(base[m.start(4) :])
    return RecordingName(None, d, hint)


def _name_tokens(text: str) -> List[str]:
    low = (text or "").lower().replace("’", "'")
    return re.findall(r"[a-zа-яіїєґ']+|\d+(?:\.\d+)?", low)


def hint_match_score(hint: str, candidate: str) -> float:
    """
    Share of the file-name words found in a course name / calendar title, e.g.
    'Blender Pro3' vs 'Blender Pro/Ващишин' -> 2/3, vs 'Blender Pro 3' -> 1.0. Words may be glued
    in the course name ('Unity Pro' is fully found in 'UnityPro/пн-ср/Ващишин').
    """
    tokens = _name_tokens(hint)
    if not tokens:
        return 0.0
    cand_tokens = set(_name_tokens(candidate))
    glued = "".join(re.findall(r"[a-zа-яіїєґ0-9]+", (candidate or "").lower()))
    found = 0
    for t in tokens:
        is_number = t[0].isdigit()
        # numbers ("3", "1.0") must be a separate word, otherwise "3" would be found in any "...3..."
        if t in cand_tokens or (not is_number and len(t) >= 2 and t in glued):
            found += 1
    return found / len(tokens)


def _best_by_hint(hint: str, candidates: List[Tuple[str, Any]], min_score: float = 0.999) -> Optional[Any]:
    """
    The candidate whose name best matches the hint (at least `min_score`); None when nothing matches
    or two different candidates match equally well. One object may appear under several names.
    """
    if not hint:
        return None
    best_score = 0.0
    best: List[Any] = []
    for name, obj in candidates:
        score = hint_match_score(hint, name)
        if score < min_score - 1e-9 or score < best_score - 1e-9:
            continue
        if score > best_score + 1e-9:
            best_score, best = score, [obj]
        elif all(obj is not b for b in best):
            best.append(obj)
    return best[0] if len(best) == 1 else None


def _parse_item_name(item: Dict[str, Any], tz_name: str) -> RecordingName:
    """Folder name first (Zoom layout); a loose / renamed video file carries the info in its own name."""
    by_folder = parse_recording_name(str(item.get("folder_name", "")), tz_name)
    by_file = parse_recording_name(str(item.get("mp4_filename", "")), tz_name)
    if by_folder.rec_dt or by_folder.rec_date:
        return RecordingName(by_folder.rec_dt, by_folder.rec_date, by_folder.hint or by_file.hint)
    if by_file.rec_dt or by_file.rec_date:
        return by_file
    return RecordingName(None, None, by_folder.hint or by_file.hint)


def _occurrences_on_date(slot: ScheduleSlot, d: date, tz_name: str) -> List[datetime]:
    tz = safe_zoneinfo(tz_name)
    noon = datetime(d.year, d.month, d.day, 12, 0, tzinfo=tz)
    return [occ for occ in _slot_occurrences_around(slot, noon, days=1) if occ.astimezone(tz).date() == d]


def _slot_names(slot: ScheduleSlot, aliases: List[CourseAlias]) -> List[str]:
    names = [slot.course_name]
    names += [a.raw_title for a in aliases if a.course_name == slot.course_name and a.raw_title and not a.is_ignored]
    return names


def _slot_time_by_hint(
    d: date, hint: str, slots: List[ScheduleSlot], aliases: List[CourseAlias], tz_name: str
) -> Optional[datetime]:
    """A file dated without a time: the lesson that day whose course name matches the file name."""
    candidates: List[Tuple[str, Any]] = []
    for s in slots:
        for occ in _occurrences_on_date(s, d, tz_name):
            for name in _slot_names(s, aliases):
                candidates.append((name, occ))
    return _best_by_hint(hint, candidates, min_score=0.6)


def _event_time_by_hint(
    d: date,
    hint: str,
    calendar_events: List[Dict[str, Any]],
    alias_by_key: Dict[str, CourseAlias],
    alias_by_series: Dict[str, CourseAlias],
    tz_name: str,
) -> Optional[datetime]:
    tz = safe_zoneinfo(tz_name)
    candidates: List[Tuple[str, Any]] = []
    for ev in calendar_events:
        if ev["start_dt"].astimezone(tz).date() != d:
            continue
        alias = alias_by_series.get(ev["series_id"]) or alias_by_key.get(ev["alias_key"])
        if alias and alias.is_ignored:
            continue
        candidates.append((ev["summary"], ev["start_dt"]))
        if alias and alias.course_name:
            candidates.append((alias.course_name, ev["start_dt"]))
    return _best_by_hint(hint, candidates, min_score=0.6)


def file_fingerprint(size_bytes: Optional[int], mtime_ms: Optional[int]) -> Optional[str]:
    """Identity of a video file from its size and modification time (the browser gives no creation date)."""
    if not size_bytes or size_bytes <= 0 or not mtime_ms or mtime_ms <= 0:
        return None
    return hashlib.sha256(f"{int(size_bytes)}:{int(mtime_ms)}".encode()).hexdigest()[:32]


def _same_file(rec: UploadRecord, size_bytes: int, fingerprint: Optional[str]) -> bool:
    """False only when we know the record came from a different file than the one scanned now."""
    if rec.file_fingerprint and fingerprint:
        return rec.file_fingerprint == fingerprint
    if rec.file_size_bytes and size_bytes:
        return int(rec.file_size_bytes) == int(size_bytes)
    return True  # uploads made before sizes were stored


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
    # newest first; a reused name may have several records, one per file that carried it
    records_by_folder: Dict[str, List[UploadRecord]] = {}
    for r in existing_records:
        records_by_folder.setdefault(r.folder_name, []).append(r)

    schedule_tz = user.timezone or "Europe/Kyiv"
    sorted_items = sorted(items, key=lambda x: x.get("folder_name", ""))

    from app.services.calendar_parser import extract_teacher_surname

    aliases = db.query(CourseAlias).filter(CourseAlias.user_id == user.id).all()
    alias_by_key: Dict[str, CourseAlias] = {a.alias_key: a for a in aliases}
    alias_by_series: Dict[str, CourseAlias] = {a.external_series_id: a for a in aliases if a.external_series_id}
    thumbs = db.query(Thumbnail).filter(or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True))).all()
    thumbs_dicts: List[Dict[str, Any]] = [{"id": t.id, "name": t.name} for t in thumbs]
    teacher_surname = extract_teacher_surname(user.name, [s.course_name for s in slots])
    school_admin_email = ""

    # Pre-parse all recording timestamps so we can batch-fetch live Google Calendar events once.
    # Files named only with a date ("07.12.26 Blender Pro3.mp4") get the time of the lesson that day
    # whose course name matches the rest of the file name.
    names: List[RecordingName] = [_parse_item_name(it, recording_timezone) for it in sorted_items]
    rec_dts_by_idx: List[Optional[datetime]] = []
    for n in names:
        rec_dt = n.rec_dt
        if rec_dt is None and n.rec_date and n.hint:
            rec_dt = _slot_time_by_hint(n.rec_date, n.hint, slots, aliases, recording_timezone)
        rec_dts_by_idx.append(rec_dt)
    valid_dts = [d for d in rec_dts_by_idx if d is not None]
    rec_tz = safe_zoneinfo(recording_timezone)
    valid_dts += [
        datetime(n.rec_date.year, n.rec_date.month, n.rec_date.day, tzinfo=rec_tz) + offset
        for n, d in zip(names, rec_dts_by_idx, strict=True)
        if d is None and n.rec_date and n.hint
        for offset in (timedelta(hours=0), timedelta(hours=24))
    ]

    calendar_events: List[Dict[str, Any]] = []

    from app.services.google_calendar_service import calendar_feature_enabled

    if user.google_calendar_sync_enabled and valid_dts and calendar_feature_enabled(user):
        try:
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
        except Exception:
            logger.exception("Live Google Calendar lookup failed during preview; falling back to weekly slots")
            calendar_events = []

    if calendar_events:
        for idx, n in enumerate(names):
            if rec_dts_by_idx[idx] is None and n.rec_date and n.hint:
                rec_dts_by_idx[idx] = _event_time_by_hint(
                    n.rec_date, n.hint, calendar_events, alias_by_key, alias_by_series, recording_timezone
                )

    # Known courses (schedule + saved calendar aliases) for "the file name says which course it is"
    known_courses: List[Tuple[str, Dict[str, Any]]] = []
    for s in slots:
        info = {"course_name": s.course_name, "lms_course_id": s.lms_course_id, "thumbnail_id": s.thumbnail_id}
        known_courses += [(name, info) for name in _slot_names(s, aliases)]
    for a in aliases:
        if a.is_ignored or not a.course_name:
            continue
        info = {"course_name": a.course_name, "lms_course_id": a.lms_course_id, "thumbnail_id": a.thumbnail_id}
        known_courses += [(a.course_name, info), (a.raw_title, info)]
    # the same course listed by several slots / aliases is one candidate, not an ambiguity
    by_course: Dict[str, Dict[str, Any]] = {}
    for _, info in known_courses:
        by_course.setdefault(info["course_name"], info)
    known_courses = [(name, by_course[info["course_name"]]) for name, info in known_courses]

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

        rec_name = names[idx]
        rec_date_only: Optional[date] = rec_name.rec_date if rec_dt is None else None
        suggested: Optional[Dict[str, Any]] = None
        if not resolved_course_name and rec_name.hint and (rec_dt or rec_date_only):
            known = _best_by_hint(rec_name.hint, known_courses)
            if known:
                resolved_course_name = known["course_name"]
                resolved_lms_id = known["lms_course_id"]
                resolved_thumb_id = known["thumbnail_id"]
                match_source = "filename"
            else:
                suggested = _suggest_course(rec_name, sched_dt, teacher_surname, thumbs_dicts)

        if resolved_course_name and (sched_dt or rec_date_only):
            group_time = sched_dt.strftime("%Y-%m-%d %H:%M") if sched_dt else rec_date_only.isoformat()
            key = (group_time, resolved_course_name)
            slot_groups.setdefault(key, []).append(idx)

        parsed_entries.append(
            {
                "folder_name": folder_name,
                "mp4_filename": mp4_filename,
                "size_bytes": size_bytes,
                "local_marker_vid": local_marker_vid,
                "file_mtime_ms": item.get("file_mtime_ms"),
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
                "rec_date_only": rec_date_only,
                "course_hint": rec_name.hint,
                "suggested": suggested,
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

        display_dt = sched_dt or rec_dt
        date_only: Optional[date] = entry["rec_date_only"]
        if display_dt:
            date_display = display_dt.strftime("%d.%m.%Y %H:%M")
            youtube_date_part = display_dt.strftime("%d.%m.%Y")
            lesson_day: Optional[date] = display_dt.date()
        elif date_only:
            date_display = date_only.strftime("%d.%m.%Y")  # the file name has no time
            youtube_date_part = date_display
            lesson_day = date_only
        else:
            date_display = "Невідома дата"
            youtube_date_part = ""
            lesson_day = None

        size_now = int(entry["size_bytes"] or 0)
        fp_now = file_fingerprint(size_now, entry["file_mtime_ms"])
        prev = next(
            (r for r in records_by_folder.get(folder_name, []) if _same_file(r, size_now, fp_now)),
            None,
        )
        marker_vid = entry["local_marker_vid"]

        already_yt_url: Optional[str] = None
        if marker_vid:
            already_yt_url = f"https://youtu.be/{marker_vid}"
        elif prev and prev.youtube_status in ("uploaded", "already_uploaded") and prev.youtube_url:
            already_yt_url = prev.youtube_url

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
                "lesson_date_iso": lesson_day.isoformat() if lesson_day else "",
                "lesson_day_of_week": lesson_day.strftime("%A") if lesson_day else "",
                "has_time": bool(display_dt),
                "course_hint": entry["course_hint"],
                "suggested_course": entry["suggested"] if status == "unmatched" else None,
            }
        )

    return results


def _suggest_course(
    rec_name: RecordingName,
    sched_dt: Optional[datetime],
    teacher_surname: str,
    thumbnails: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Course name the teacher can apply with one click, built from the file name like a calendar title."""
    from app.services.calendar_parser import parse_calendar_event_heuristic

    day = sched_dt.date() if sched_dt else rec_name.rec_date
    try:
        parsed = parse_calendar_event_heuristic(
            raw_title=rec_name.hint,
            days_of_week=[day.strftime("%A")] if day else [],
            teacher_surname=teacher_surname,
            thumbnails=thumbnails,
        )
    except Exception:
        logger.exception("Could not build a course suggestion from %r", rec_name.hint)
        return None
    if not parsed.get("course_name"):
        return None
    return {
        "course_name": parsed["course_name"],
        "lms_course_id": parsed.get("lms_course_id") or "",
        "thumbnail_id": parsed.get("thumbnail_id"),
        "color": parsed.get("color") or "#3b82f6",
    }


def import_schedule_json(
    db: Session,
    user: User,
    raw_schedule: Dict[str, Any],
    replace_existing: bool = False,
    source_timezone: Optional[str] = None,
) -> int:
    tabs = course_tabs(db, user)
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
                set_slot_course(existing, c_name, tabs)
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
                        gradebook_sheet_tab=tabs.get(c_name, ""),
                        lms_course_id=lms_id,
                        thumbnail_id=matched_thumb.id if matched_thumb else None,
                        color=color,
                    )
                )
            count += 1

    db.commit()
    return count


def course_tabs(db: Session, user: User) -> Dict[str, str]:
    """
    {course_name: gradebook tab ("" = not bound)}. The tab belongs to the course but is stored on its slots:
    take this BEFORE deleting or renaming slots, or the binding goes away with the course's last slot.
    """
    out: Dict[str, str] = {}
    for s in db.query(ScheduleSlot).filter(ScheduleSlot.user_id == user.id).order_by(ScheduleSlot.id).all():
        out[s.course_name] = out.get(s.course_name) or s.gradebook_sheet_tab or ""
    return out


def set_slot_course(
    slot: ScheduleSlot, course_name: str, tabs: Dict[str, str], keep_tab_for_new_course: bool = False
) -> None:
    """
    Changes the course of an existing slot. The slot takes the new course's tab (`tabs` = course_tabs()),
    otherwise grades would go to the previous course's tab. `keep_tab_for_new_course`: the teacher renames
    a group by hand, and the schedule has no such course yet.
    """
    if slot.course_name == course_name:
        return
    if course_name in tabs or not keep_tab_for_new_course:
        slot.gradebook_sheet_tab = tabs.get(course_name, "")
    slot.course_name = course_name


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
