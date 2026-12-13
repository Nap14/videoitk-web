from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.features import CALENDAR, feature_enabled
from app.core.secret_store import (
    decrypt_str,
    delete_user_calendar_token,
    encrypt_str,
    get_google_client_secret,
    get_user_calendar_token,
    save_user_calendar_token,
)
from app.models.entities import CourseAlias, ScheduleSlot, Thumbnail, User
from app.services.calendar_parser import (
    DAYS_ORDER,
    enrich_events_with_gemini,
    extract_teacher_surname,
    is_event_from_school_admin,
    normalize_alias_key,
    parse_calendar_event_heuristic,
)
from app.services.google_oauth import fetch_credentials
from app.services.lms_service import SendPulseLmsClient, get_effective_school_id, get_school_settings
from app.services.schedule_matcher import (
    convert_weekly_slot_tz,
    course_tabs,
    hhmm_to_time,
    safe_zoneinfo,
    set_slot_course,
    time_to_hhmm,
)

logger = logging.getLogger("videoitk.gcal")

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
MATCH_EARLY_MINUTES = 5
MATCH_LATE_MINUTES = 5


def calendar_feature_enabled(user: User) -> bool:
    """Google Calendar sync is still being tested: the superadmin opens it per account in «Керування»."""
    return feature_enabled(user, CALENDAR)


def get_gemini_api_key(db: Session) -> str:
    """School-wide Gemini key, stored encrypted in school_settings (set by admin / superadmin)."""
    return decrypt_str(get_school_settings(db).gemini_api_key_encrypted or "").strip()


def set_gemini_api_key(db: Session, api_key: str) -> None:
    """Saves (or with an empty value, removes) the school-wide Gemini key."""
    ss = get_school_settings(db)
    ss.gemini_api_key_encrypted = encrypt_str((api_key or "").strip())
    db.commit()


def get_effective_calendar_admin_email(db: Optional[Session]) -> str:
    if db is None:
        return ""
    ss = get_school_settings(db)
    return (ss.calendar_admin_email or "").strip().lower()


def get_valid_calendar_credentials(user: User) -> Optional[Credentials]:
    token_info = get_user_calendar_token(user.id)
    if not token_info:
        return None

    try:
        token_copy = dict(token_info)
        if "client_id" not in token_copy or "client_secret" not in token_copy:
            cs = get_google_client_secret()
            if cs:
                inner = cs.get("web") or cs.get("installed") or {}
                token_copy.setdefault("client_id", inner.get("client_id"))
                token_copy.setdefault("client_secret", inner.get("client_secret"))
                token_copy.setdefault("token_uri", inner.get("token_uri", "https://oauth2.googleapis.com/token"))

        creds = Credentials.from_authorized_user_info(token_copy, CALENDAR_SCOPES)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                save_user_calendar_token(user.id, json.loads(creds.to_json()))
            else:
                return None
        return creds
    except Exception:
        logger.exception("Failed to load/refresh Google Calendar credentials for user %s", user.id)
        return None


def inspect_calendar_status(
    user: User,
    db: Optional[Session] = None,
    redirect_uri_hint: Optional[str] = None,
    youtube_redirect_uri_hint: Optional[str] = None,
) -> Dict[str, Any]:
    if not calendar_feature_enabled(user):
        return {"feature_enabled": False, "connected": False, "sync_enabled": False}
    has_secret = get_google_client_secret() is not None
    has_gemini = bool(get_gemini_api_key(db)) if db is not None else False
    creds = get_valid_calendar_credentials(user)
    connected = creds is not None
    school_admin_email = get_effective_calendar_admin_email(db)

    return {
        "feature_enabled": True,
        "connected": connected,
        "has_client_secret": has_secret,
        "has_gemini_key": has_gemini,
        "school_admin_email": school_admin_email,
        "sync_enabled": bool(user.google_calendar_sync_enabled and connected),
        "calendar_id": user.google_calendar_id or "primary",
        "calendar_name": user.google_calendar_name or ("Основний календар" if connected else None),
        "account_email": user.google_calendar_email if connected else None,
        "redirect_uri_hint": redirect_uri_hint,
        "youtube_redirect_uri_hint": youtube_redirect_uri_hint,
    }


def build_calendar_oauth_url(redirect_uri: str, state: str, code_verifier: str) -> str:
    cs = get_google_client_secret()
    if not cs:
        raise ValueError(
            "Google OAuth не налаштовано на сервері"
        )
    inner = cs.get("web") or cs.get("installed")
    if not inner:
        raise ValueError("Невірний формат client_secret.json (очікується об'єкт 'web' або 'installed')")

    client_config = {"web": {**inner, "redirect_uris": [redirect_uri]}}
    flow = Flow.from_client_config(client_config, scopes=CALENDAR_SCOPES, state=state, code_verifier=code_verifier)
    flow.redirect_uri = redirect_uri
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        prompt="consent",
    )
    return auth_url


def exchange_calendar_oauth_code(db: Session, user: User, code: str, redirect_uri: str, code_verifier: str) -> None:
    cs = get_google_client_secret()
    if not cs:
        raise ValueError("Google OAuth не налаштовано на сервері")

    inner = cs.get("web") or cs.get("installed")
    client_config = {"web": {**inner, "redirect_uris": [redirect_uri]}}
    flow = Flow.from_client_config(client_config, scopes=CALENDAR_SCOPES, code_verifier=code_verifier)
    flow.redirect_uri = redirect_uri
    creds = fetch_credentials(flow, code, CALENDAR_SCOPES)

    save_user_calendar_token(user.id, json.loads(creds.to_json()))

    school_admin_email = get_effective_calendar_admin_email(db)
    calendars = list_user_calendars(creds, school_admin_email=school_admin_email)
    primary_email: Optional[str] = None
    best_cal: Optional[Dict[str, Any]] = None

    for c in calendars:
        if c.get("primary"):
            primary_email = str(c.get("id") or "")
        # Prefer a secondary shared calendar authored by school_admin_email if found
        if c.get("recommended") and not c.get("primary") and best_cal is None:
            best_cal = c

    if best_cal is None and calendars:
        recommended_any = next((c for c in calendars if c.get("recommended")), None)
        existing_match = next((c for c in calendars if c["id"] == user.google_calendar_id), None)
        best_cal = recommended_any or existing_match or next((c for c in calendars if c.get("primary")), calendars[0])

    if primary_email:
        user.google_calendar_email = primary_email
    if best_cal:
        user.google_calendar_id = best_cal["id"]
        user.google_calendar_name = best_cal["summary"]
    user.google_calendar_sync_enabled = True
    db.commit()


def disconnect_google_calendar(db: Session, user: User) -> None:
    delete_user_calendar_token(user.id)
    user.google_calendar_sync_enabled = False
    user.google_calendar_email = None
    user.google_calendar_name = None
    user.google_calendar_id = "primary"
    db.commit()


def _calendar_has_school_admin_events(
    service: Any,
    calendar_id: str,
    admin_email_low: str,
) -> bool:
    if not admin_email_low:
        return False
    try:
        probe_min = (datetime.now(safe_zoneinfo("UTC")) - timedelta(days=30)).isoformat()
        res = (
            service.events()
            .list(
                calendarId=calendar_id,
                timeMin=probe_min,
                maxResults=8,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        for ev in res.get("items") or []:
            c_em = str((ev.get("creator") or {}).get("email") or "").strip().lower()
            o_em = str((ev.get("organizer") or {}).get("email") or "").strip().lower()
            if c_em == admin_email_low or o_em == admin_email_low:
                return True
    except Exception as exc:
        logger.debug("Calendar ownership probe failed for %s: %s", calendar_id, exc)
    return False


def list_user_calendars(creds: Credentials, school_admin_email: str = "") -> List[Dict[str, Any]]:
    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    res = service.calendarList().list(maxResults=100).execute()
    items = res.get("items", []) or []

    admin_low = (school_admin_email or "").strip().lower()
    out: List[Dict[str, Any]] = []
    for item in items:
        cid = str(item.get("id") or "").strip()
        if (
            not cid
            or cid.endswith("#holiday@group.v.calendar.google.com")
            or cid.endswith("#contacts@group.v.calendar.google.com")
        ):
            continue
        summary = str(item.get("summaryOverride") or item.get("summary") or cid).strip()
        is_primary = bool(item.get("primary"))

        recommended = False
        if admin_low:
            if cid.lower() == admin_low:
                recommended = True
            elif not is_primary:
                recommended = _calendar_has_school_admin_events(service, cid, admin_low)

        out.append(
            {
                "id": cid,
                "summary": summary,
                "primary": is_primary,
                "recommended": recommended,
                "background_color": item.get("backgroundColor") or "#3b82f6",
                "access_role": item.get("accessRole") or "",
            }
        )

    out.sort(key=lambda c: (not c["recommended"], not c["primary"], c["summary"].lower()))
    return out


def _parse_gcal_datetime(dt_str: str) -> Optional[datetime]:
    if not dt_str:
        return None
    normalized = dt_str.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=safe_zoneinfo(settings.SCHOOL_TIMEZONE))
        return dt
    except ValueError:
        return None


def fetch_calendar_events(
    creds: Credentials,
    calendar_id: str,
    time_min: datetime,
    time_max: datetime,
) -> List[Dict[str, Any]]:
    """
    Fetches concrete expanded event instances (`singleEvents=True`) between `time_min` and `time_max`.
    """
    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    t_min_iso = time_min.astimezone(safe_zoneinfo("UTC")).isoformat()
    t_max_iso = time_max.astimezone(safe_zoneinfo("UTC")).isoformat()

    res = (
        service.events()
        .list(
            calendarId=calendar_id or "primary",
            timeMin=t_min_iso,
            timeMax=t_max_iso,
            singleEvents=True,
            orderBy="startTime",
            maxResults=500,
        )
        .execute()
    )
    raw_items = res.get("items", []) or []
    events: List[Dict[str, Any]] = []

    for item in raw_items:
        if item.get("status") == "cancelled":
            continue
        # Skip events explicitly declined by the teacher
        attendees = item.get("attendees") or []
        if any(a.get("self") and a.get("responseStatus") == "declined" for a in attendees if isinstance(a, dict)):
            continue

        start_info = item.get("start") or {}
        end_info = item.get("end") or {}
        # All-day events have 'date' instead of 'dateTime' -> not Zoom lessons
        if "dateTime" not in start_info or "dateTime" not in end_info:
            continue

        start_dt = _parse_gcal_datetime(start_info["dateTime"])
        end_dt = _parse_gcal_datetime(end_info["dateTime"])
        if not start_dt or not end_dt or end_dt <= start_dt:
            continue

        summary = str(item.get("summary") or "").strip()
        if not summary:
            continue

        dur_mins = int(round((end_dt - start_dt).total_seconds() / 60.0))
        dur_mins = max(15, min(360, dur_mins))

        # For an instance of a recurring series Google reports where it was originally scheduled;
        # a different actual start means a one-off move (it must not become a permanent weekly slot).
        orig_info = item.get("originalStartTime") or {}
        original_start_dt = _parse_gcal_datetime(orig_info["dateTime"]) if orig_info.get("dateTime") else None
        is_moved_once = bool(item.get("recurringEventId") and original_start_dt and original_start_dt != start_dt)

        ev_id = str(item.get("id") or "")
        series_id = str(item.get("recurringEventId") or ev_id)
        creator_email = str((item.get("creator") or {}).get("email") or "")
        organizer_email = str((item.get("organizer") or {}).get("email") or "")

        events.append(
            {
                "event_id": ev_id,
                "series_id": series_id,
                "is_recurring": bool(item.get("recurringEventId")),
                "summary": summary,
                "alias_key": normalize_alias_key(summary),
                "start_dt": start_dt,
                "end_dt": end_dt,
                "original_start_dt": original_start_dt if is_moved_once else start_dt,
                "is_moved_once": is_moved_once,
                "duration_minutes": dur_mins,
                "creator_email": creator_email,
                "organizer_email": organizer_email,
                "color_id": str(item.get("colorId") or ""),
            }
        )

    events.sort(key=lambda e: e["start_dt"])
    return events


def calendar_series_end_reason(
    creds: Credentials,
    calendar_id: str,
    series_id: str,
    from_dt: datetime,
) -> Optional[str]:
    """
    Why a calendar series no longer produces lessons from `from_dt` on, or None if it still does.
    A series missing from one week is NOT enough (one-off cancellation, holidays): we ask Google whether the
    event was deleted / cancelled, or has no remaining occurrences from this week on.
    Any other API error -> None (never propose deleting a slot on a guess).
    """
    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    ev: Optional[Dict[str, Any]] = None
    cal = calendar_id or "primary"
    # The teacher may have switched calendars since the slot was linked: look in "primary" too before
    # concluding the event is gone.
    for candidate in dict.fromkeys([cal, "primary"]):
        try:
            ev = service.events().get(calendarId=candidate, eventId=series_id).execute()
            cal = candidate
            break
        except HttpError as exc:
            status = getattr(getattr(exc, "resp", None), "status", None)
            if status not in (404, 410):
                return None
        except Exception:
            logger.warning("Calendar series check failed for %s", series_id, exc_info=True)
            return None
    if ev is None:
        return "Подію видалено з Google Calendar"

    if ev.get("status") == "cancelled":
        return "Подію скасовано в Google Calendar"

    t_min = from_dt.astimezone(safe_zoneinfo("UTC")).isoformat()
    try:
        if ev.get("recurrence"):
            res = (
                service.events()
                .instances(calendarId=cal, eventId=series_id, timeMin=t_min, maxResults=1, showDeleted=False)
                .execute()
            )
            if not (res.get("items") or []):
                return "Серія подій у Google Calendar закінчилася"
            return None
    except Exception:
        logger.warning("Calendar instances check failed for %s", series_id, exc_info=True)
        return None

    # A single (non-recurring) event: gone once it is entirely in the past
    end_dt = _parse_gcal_datetime(str((ev.get("end") or {}).get("dateTime") or ""))
    if end_dt and end_dt < from_dt:
        return "Разова подія вже минула, повторень у Google Calendar немає"
    return None


DAY_SHORT_UK = {
    "Monday": "Пн", "Tuesday": "Вт", "Wednesday": "Ср", "Thursday": "Чт",
    "Friday": "Пт", "Saturday": "Сб", "Sunday": "Нд",
}


def calendar_series_regular_times(
    creds: Credentials,
    calendar_id: str,
    series_id: str,
    from_dt: datetime,
    school_tz: Any,
    weeks: int = 4,
) -> Optional[set[Tuple[str, str]]]:
    """
    Regular (school-time) weekday+time slots of a recurring series over the next `weeks` weeks, taken from each
    occurrence's ORIGINAL start, cancelled occurrences included (so a one-off cancellation or move never hides
    a regular time). None if Google could not be asked.
    """
    service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    utc = safe_zoneinfo("UTC")
    try:
        res = (
            service.events()
            .instances(
                calendarId=calendar_id or "primary",
                eventId=series_id,
                timeMin=from_dt.astimezone(utc).isoformat(),
                timeMax=(from_dt + timedelta(days=7 * weeks)).astimezone(utc).isoformat(),
                showDeleted=True,
                maxResults=100,
            )
            .execute()
        )
    except Exception:
        logger.warning("Calendar regular-times check failed for %s", series_id, exc_info=True)
        return None
    times: set[Tuple[str, str]] = set()
    for inst in res.get("items") or []:
        info = inst.get("originalStartTime") or inst.get("start") or {}
        dt = _parse_gcal_datetime(str(info.get("dateTime") or ""))
        if dt:
            local = dt.astimezone(school_tz)
            times.add((local.strftime("%A"), local.strftime("%H:%M")))
    return times


def _load_user_thumbnails_dicts(db: Session, user: User) -> List[Dict[str, Any]]:
    thumbs = (
        db.query(Thumbnail)
        .filter(or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)))
        .all()
    )
    return [{"id": t.id, "name": t.name} for t in thumbs]


def re_search_days_hint(token: str) -> bool:
    low = token.lower()
    return any(
        d in low
        for d in ("пн", "вт", "ср", "чт", "пт", "сб", "нд", "pro", "unity", "python", "blender", "roblox")
    )


def _find_matching_existing_slot_by_content(
    parsed: Dict[str, Any],
    slots: Sequence[ScheduleSlot],
) -> Optional[ScheduleSlot]:
    """
    Finds an existing ScheduleSlot belonging to the same student+subject or exact course_name
    (useful when a recurring lesson moved to a new time or had a one-off reschedule!).
    """
    target_cname = (parsed.get("course_name") or "").strip().lower()
    if target_cname:
        for s in slots:
            if s.course_name.strip().lower() == target_cname:
                return s

    surname = (parsed.get("student_surname") or "").strip().lower()
    subj = (parsed.get("subject") or "").strip().lower()
    if surname and len(surname) >= 3 and subj:
        candidates = [
            s
            for s in slots
            if surname in s.course_name.lower() and subj in s.course_name.lower()
        ]
        if len(candidates) == 1:
            return candidates[0]
    return None


def build_weekly_sync_preview(
    db: Session,
    user: User,
    week_offset: int = 0,
    use_ai: bool = True,
) -> Dict[str, Any]:
    creds = get_valid_calendar_credentials(user)
    if not creds:
        raise ValueError("Google Calendar ще не підключено. Підключіть його у вкладці «Налаштування».")

    school_tz_name = settings.SCHOOL_TIMEZONE
    school_tz = safe_zoneinfo(school_tz_name)
    teacher_tz_name = user.timezone or school_tz_name

    now_school = datetime.now(school_tz)
    monday_date = (now_school - timedelta(days=now_school.weekday())).date() + timedelta(days=week_offset * 7)
    sunday_date = monday_date + timedelta(days=6)

    week_start = datetime(monday_date.year, monday_date.month, monday_date.day, 0, 0, 0, tzinfo=school_tz)
    week_end = week_start + timedelta(days=7)

    raw_events = fetch_calendar_events(
        creds=creds,
        calendar_id=user.google_calendar_id or "primary",
        time_min=week_start,
        time_max=week_end,
    )

    slots = db.query(ScheduleSlot).filter(ScheduleSlot.user_id == user.id).all()
    aliases = db.query(CourseAlias).filter(CourseAlias.user_id == user.id).all()
    thumbnails = _load_user_thumbnails_dicts(db, user)

    alias_by_key: Dict[str, CourseAlias] = {a.alias_key: a for a in aliases}
    alias_by_series: Dict[str, CourseAlias] = {
        a.external_series_id: a for a in aliases if a.external_series_id
    }
    slot_by_day_time: Dict[Tuple[str, str], ScheduleSlot] = {
        (s.day_of_week, time_to_hhmm(s.start_time)): s for s in slots
    }
    slot_by_series: Dict[str, ScheduleSlot] = {
        s.external_event_series_id: s for s in slots if s.external_event_series_id
    }

    # Fetch SendPulse LMS courses (non-fatal if LMS token is missing/expired)
    lms_courses: List[Dict[str, Any]] = []
    lms_warning: Optional[str] = None
    school_id = get_effective_school_id(db, user)
    if user.lms_token and school_id:
        lms_courses, lms_err = SendPulseLmsClient(user.lms_token).list_courses(school_id)
        if lms_err:
            lms_warning = lms_err
    else:
        lms_warning = "Токен SendPulse LMS не активний — автопідбір ID курсів із LMS тимчасово недоступний"

    lms_name_by_id = {c["id"]: c["name"] for c in lms_courses}
    school_admin_email = get_effective_calendar_admin_email(db)

    teacher_surname = extract_teacher_surname(user.name, [s.course_name for s in slots])
    known_surnames = [
        p.strip()
        for cname in [*(s.course_name for s in slots), *(a.course_name for a in aliases if not a.is_ignored)]
        for idx, p in enumerate((cname or "").split("/"))
        if idx == 0 and len((cname or "").split("/")) >= 3 and not re_search_days_hint(p.strip())
    ]

    # Pre-convert each event to school wall-clock day/time and group days per alias_key
    occurrences: List[Dict[str, Any]] = []
    days_by_alias_key: Dict[str, List[str]] = {}
    seen_day_time_key: set[Tuple[str, str, str]] = set()

    for ev in raw_events:
        dt_school = ev["start_dt"].astimezone(school_tz)
        s_day = dt_school.strftime("%A")
        s_hhmm = dt_school.strftime("%H:%M")
        dedup_key = (s_day, s_hhmm, ev["alias_key"])
        if dedup_key in seen_day_time_key:
            continue
        seen_day_time_key.add(dedup_key)

        days_by_alias_key.setdefault(ev["alias_key"], []).append(s_day)
        disp_day, disp_hhmm = convert_weekly_slot_tz(s_day, s_hhmm, school_tz_name, teacher_tz_name)
        orig_school = (ev.get("original_start_dt") or ev["start_dt"]).astimezone(school_tz)
        occurrences.append(
            {
                **ev,
                "is_moved_once": bool(ev.get("is_moved_once")),
                "original_school_day_of_week": orig_school.strftime("%A"),
                "original_school_start_time": orig_school.strftime("%H:%M"),
                "school_day_of_week": s_day,
                "school_start_time": s_hhmm,
                "day_of_week": disp_day,
                "start_time": disp_hhmm,
                "event_date": dt_school.strftime("%d.%m.%Y"),
            }
        )

    # Resolve course mapping per unique alias_key
    resolved_by_key: Dict[str, Dict[str, Any]] = {}
    needs_ai_list: List[Dict[str, Any]] = []

    for occ in occurrences:
        akey = occ["alias_key"]
        if akey in resolved_by_key:
            continue

        series_id = occ["series_id"]
        saved_alias = alias_by_series.get(series_id) or alias_by_key.get(akey)
        if saved_alias:
            resolved_by_key[akey] = {
                "is_ignored": saved_alias.is_ignored,
                "course_name": saved_alias.course_name,
                "lms_course_id": saved_alias.lms_course_id,
                "lms_course_name": lms_name_by_id.get(saved_alias.lms_course_id),
                "thumbnail_id": saved_alias.thumbnail_id,
                "color": saved_alias.color,
                "match_method": "alias",
            }
            continue

        heur = parse_calendar_event_heuristic(
            raw_title=occ["summary"],
            days_of_week=days_by_alias_key.get(akey, [occ["school_day_of_week"]]),
            teacher_surname=teacher_surname,
            thumbnails=thumbnails,
            lms_courses=lms_courses,
            known_surnames=known_surnames,
            creator_email=occ["creator_email"],
            organizer_email=occ["organizer_email"],
            school_admin_email=school_admin_email,
        )

        # Check if an existing ScheduleSlot already matches this series or (if it's a school lesson!) same student+subject
        matched_slot = slot_by_series.get(series_id)
        if not matched_slot and heur["is_lesson"]:
            matched_slot = _find_matching_existing_slot_by_content(heur, slots)
            same_time_slot = slot_by_day_time.get((occ["school_day_of_week"], occ["school_start_time"]))
            if not matched_slot and same_time_slot:
                subj_low = (heur.get("subject") or "").lower()
                stu_low = (heur.get("student_surname") or "").lower()
                st_cname_low = same_time_slot.course_name.lower()
                if (stu_low and stu_low in st_cname_low) or (
                    not heur["is_individual"] and subj_low and subj_low in st_cname_low
                ):
                    matched_slot = same_time_slot

        if matched_slot:
            lms_cid = matched_slot.lms_course_id or heur["lms_course_id"]
            resolved_by_key[akey] = {
                "is_ignored": False,
                "course_name": matched_slot.course_name,
                "lms_course_id": lms_cid,
                "lms_course_name": lms_name_by_id.get(lms_cid),
                "thumbnail_id": matched_slot.thumbnail_id or heur["thumbnail_id"],
                "color": matched_slot.color or heur["color"],
                "match_method": "existing_slot",
            }
            # If existing slot was missing lms_course_id and LMS courses exist, still let AI try to find lms_course_id
            if not lms_cid and lms_courses:
                needs_ai_list.append(
                    {
                        "alias_key": akey,
                        "raw_title": occ["summary"],
                        "days_of_week": days_by_alias_key.get(akey, []),
                        "duration_minutes": occ["duration_minutes"],
                        "creator_email": occ["creator_email"],
                        **resolved_by_key[akey],
                    }
                )
            continue

        entry = {
            "is_ignored": not heur["is_lesson"],
            "course_name": heur["course_name"],
            "lms_course_id": heur["lms_course_id"],
            "lms_course_name": heur["lms_course_name"],
            "thumbnail_id": heur["thumbnail_id"],
            "color": heur["color"],
            "match_method": "heuristic",
        }
        resolved_by_key[akey] = entry
        needs_ai_list.append(
            {
                "alias_key": akey,
                "raw_title": occ["summary"],
                "days_of_week": days_by_alias_key.get(akey, []),
                "duration_minutes": occ["duration_minutes"],
                "creator_email": occ["creator_email"],
                **entry,
            }
        )

    # Level 3: Optional Gemini AI batch refinement for unknown / unmapped events
    gemini_key = get_gemini_api_key(db)
    ai_used = False
    if use_ai and gemini_key and needs_ai_list:
        existing_examples = [
            {"course_name": s.course_name, "lms_course_id": s.lms_course_id} for s in slots
        ]
        ai_results = enrich_events_with_gemini(
            api_key=gemini_key,
            events_to_resolve=needs_ai_list,
            teacher_name=user.name,
            teacher_surname=teacher_surname,
            existing_courses=existing_examples,
            lms_courses=lms_courses,
            thumbnails=thumbnails,
            school_admin_email=school_admin_email,
        )
        if ai_results:
            ai_used = True
            for akey, ai_item in ai_results.items():
                cur = resolved_by_key.get(akey)
                if not cur:
                    continue
                if cur["match_method"] == "existing_slot":
                    # Only backfill missing LMS course ID for existing slots; preserve teacher's playlist name
                    if not cur["lms_course_id"] and ai_item.get("lms_course_id"):
                        cur["lms_course_id"] = ai_item["lms_course_id"]
                        cur["lms_course_name"] = lms_name_by_id.get(ai_item["lms_course_id"])
                        cur["match_method"] = "ai"
                else:
                    cur["is_ignored"] = not ai_item.get("is_lesson", True)
                    if ai_item.get("course_name"):
                        cur["course_name"] = ai_item["course_name"]
                    if ai_item.get("lms_course_id"):
                        cur["lms_course_id"] = ai_item["lms_course_id"]
                        cur["lms_course_name"] = lms_name_by_id.get(ai_item["lms_course_id"])
                    if ai_item.get("thumbnail_id") is not None:
                        cur["thumbnail_id"] = ai_item["thumbnail_id"]
                    cur["match_method"] = "ai"

    # Assemble final preview items ordered by day of week & start time
    preview_items: List[Dict[str, Any]] = []
    for occ in occurrences:
        akey = occ["alias_key"]
        res_info = resolved_by_key[akey]
        existing_at_time = slot_by_day_time.get((occ["school_day_of_week"], occ["school_start_time"]))

        action = "skip" if res_info["is_ignored"] else "create"
        conflict_course: Optional[str] = None
        moved_once = bool(occ.get("is_moved_once"))
        if moved_once and not res_info["is_ignored"]:
            # One-off move: the weekly grid keeps the regular time; the upload matcher uses the live event.
            action = "moved_once"
        elif not res_info["is_ignored"] and existing_at_time:
            if existing_at_time.course_name == res_info["course_name"]:
                action = "update"
            else:
                action = "replace"
                conflict_course = existing_at_time.course_name

        # Nothing would change on apply: same course already sits at this time with identical settings,
        # or the event was saved as "ignore" earlier. The popup hides such rows by default.
        if res_info["is_ignored"]:
            unchanged = res_info["match_method"] == "alias"
        elif moved_once:
            # Nothing to do if the regular slot exists; otherwise show it so the teacher notices
            unchanged = (occ["original_school_day_of_week"], occ["original_school_start_time"]) in slot_by_day_time
        else:
            unchanged = existing_at_time is not None and (
                existing_at_time.course_name == res_info["course_name"]
                and (existing_at_time.lms_course_id or "") == (res_info["lms_course_id"] or "")
                and existing_at_time.thumbnail_id == res_info["thumbnail_id"]
                and (existing_at_time.color or "") == (res_info["color"] or "")
                and existing_at_time.duration_minutes == occ["duration_minutes"]
            )

        preview_items.append(
            {
                "event_id": occ["event_id"],
                "series_id": occ["series_id"],
                "is_recurring": occ["is_recurring"],
                "raw_title": occ["summary"],
                "alias_key": akey,
                "creator_email": occ["creator_email"],
                "event_date": occ["event_date"],
                "day_of_week": occ["day_of_week"],
                "start_time": occ["start_time"],
                "school_day_of_week": occ["school_day_of_week"],
                "school_start_time": occ["school_start_time"],
                "duration_minutes": occ["duration_minutes"],
                "is_ignored": res_info["is_ignored"],
                "course_name": res_info["course_name"],
                "lms_course_id": res_info["lms_course_id"],
                "lms_course_name": res_info.get("lms_course_name"),
                "thumbnail_id": res_info["thumbnail_id"],
                "color": res_info["color"],
                "match_method": res_info["match_method"],
                "action": action,
                "existing_slot_id": existing_at_time.id if existing_at_time else None,
                "conflict_course_name": conflict_course,
                "unchanged": unchanged,
                "is_moved_once": moved_once,
                "original_school_day_of_week": occ["original_school_day_of_week"],
                "original_school_start_time": occ["original_school_start_time"],
            }
        )

    preview_items.sort(
        key=lambda x: (
            DAYS_ORDER.index(x["day_of_week"]) if x["day_of_week"] in DAYS_ORDER else 9,
            x["start_time"],
        )
    )

    # Slots linked to a calendar series that has ended -> offer to delete them. Only slots that were synced
    # with the calendar (have a series id); manually created slots are never proposed.
    week_series_ids = {ev["series_id"] for ev in raw_events}
    # Regular (originally scheduled) school times of each series seen this week
    week_regular_times: Dict[str, set[Tuple[str, str]]] = {}
    for occ in occurrences:
        week_regular_times.setdefault(occ["series_id"], set()).add(
            (occ["original_school_day_of_week"], occ["original_school_start_time"])
        )
    removed_slots: List[Dict[str, Any]] = []
    end_reason_by_series: Dict[str, Optional[str]] = {}
    regular_times_by_series: Dict[str, Optional[set[Tuple[str, str]]]] = {}
    for s in slots:
        sid = s.external_event_series_id
        if not sid:
            continue
        slot_key = (s.day_of_week, time_to_hhmm(s.start_time))
        if sid in week_series_ids:
            if slot_key in week_regular_times.get(sid, set()):
                continue
            # The series runs this week but not at this slot's time (e.g. the slot was created from a one-off
            # move). Confirm over the next weeks, cancelled occurrences included, before proposing anything.
            if sid not in regular_times_by_series:
                regular_times_by_series[sid] = calendar_series_regular_times(
                    creds, user.google_calendar_id or "primary", sid, week_start, school_tz
                )
            regular = regular_times_by_series[sid]
            if regular is None or slot_key in regular:
                continue
            when = ", ".join(
                f"{DAY_SHORT_UK.get(d, d)} {t}"
                for d, t in sorted(regular, key=lambda x: (DAYS_ORDER.index(x[0]) if x[0] in DAYS_ORDER else 9, x[1]))
            )
            removed_slots.append(
                {
                    "slot_id": s.id,
                    "course_name": s.course_name,
                    "school_day_of_week": s.day_of_week,
                    "school_start_time": slot_key[1],
                    "duration_minutes": s.duration_minutes,
                    "reason": f"У Google Calendar цей урок іде {when or 'в інший час'}; слот, схоже, створено з разового перенесення",
                }
            )
            continue
        if sid not in end_reason_by_series:
            end_reason_by_series[sid] = calendar_series_end_reason(
                creds, user.google_calendar_id or "primary", sid, week_start
            )
        reason = end_reason_by_series[sid]
        if reason:
            removed_slots.append(
                {
                    "slot_id": s.id,
                    "course_name": s.course_name,
                    "school_day_of_week": s.day_of_week,
                    "school_start_time": time_to_hhmm(s.start_time),
                    "duration_minutes": s.duration_minutes,
                    "reason": reason,
                }
            )
    removed_slots.sort(key=lambda x: (DAYS_ORDER.index(x["school_day_of_week"]) if x["school_day_of_week"] in DAYS_ORDER else 9, x["school_start_time"]))

    return {
        "calendar_id": user.google_calendar_id or "primary",
        "calendar_name": user.google_calendar_name or "Основний календар",
        "week_start": monday_date.strftime("%d.%m.%Y"),
        "week_end": sunday_date.strftime("%d.%m.%Y"),
        "timezone": teacher_tz_name,
        "school_timezone": school_tz_name,
        "ai_available": bool(gemini_key),
        "ai_used": ai_used,
        "lms_courses": lms_courses,
        "lms_warning": lms_warning,
        "items": preview_items,
        "removed_slots": removed_slots,
    }


def upsert_course_alias(
    db: Session,
    user: User,
    raw_title: str,
    is_ignored: bool,
    course_name: str,
    lms_course_id: str = "",
    thumbnail_id: Optional[int] = None,
    color: str = "#3b82f6",
    external_series_id: Optional[str] = None,
) -> CourseAlias:
    akey = normalize_alias_key(raw_title)
    if not akey:
        raise ValueError("Порожня назва події для еліасу")

    existing = (
        db.query(CourseAlias)
        .filter(CourseAlias.user_id == user.id, CourseAlias.alias_key == akey)
        .first()
    )
    if existing:
        existing.raw_title = raw_title.strip()[:255]
        existing.is_ignored = is_ignored
        existing.course_name = "" if is_ignored else course_name.strip()[:255]
        existing.lms_course_id = "" if is_ignored else lms_course_id.strip()[:64]
        existing.thumbnail_id = None if is_ignored else thumbnail_id
        existing.color = color or existing.color
        if external_series_id:
            existing.external_series_id = external_series_id[:255]
        return existing

    alias = CourseAlias(
        user_id=user.id,
        alias_key=akey,
        raw_title=raw_title.strip()[:255],
        external_series_id=external_series_id[:255] if external_series_id else None,
        is_ignored=is_ignored,
        course_name="" if is_ignored else course_name.strip()[:255],
        lms_course_id="" if is_ignored else lms_course_id.strip()[:64],
        thumbnail_id=None if is_ignored else thumbnail_id,
        color=color or "#3b82f6",
    )
    db.add(alias)
    return alias


def apply_calendar_sync(
    db: Session,
    user: User,
    items: Sequence[Dict[str, Any]],
    delete_slot_ids: Sequence[int] = (),
) -> Dict[str, int]:
    valid_thumb_ids = {
        t.id
        for t in db.query(Thumbnail)
        .filter(or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)))
        .all()
    }
    school_tz = settings.SCHOOL_TIMEZONE

    tabs = course_tabs(db, user)
    slots_deleted = 0
    if delete_slot_ids:
        slots_deleted = (
            db.query(ScheduleSlot)
            .filter(
                ScheduleSlot.user_id == user.id,
                ScheduleSlot.id.in_([int(i) for i in delete_slot_ids]),
                ScheduleSlot.external_event_series_id.isnot(None),
            )
            .delete(synchronize_session=False)
        )
        db.flush()

    aliases_saved = 0
    slots_created = 0
    slots_updated = 0
    ignored_count = 0
    seen_alias_keys: set[str] = set()

    for item in items:
        raw_title = str(item.get("raw_title") or "").strip()
        if not raw_title:
            continue
        is_ignored = bool(item.get("is_ignored", False))
        include_slot = bool(item.get("include_in_schedule", True)) and not is_ignored
        cname = str(item.get("course_name") or "").strip()
        lms_cid = str(item.get("lms_course_id") or "").strip()
        raw_tid = item.get("thumbnail_id")
        tid = int(raw_tid) if isinstance(raw_tid, int) and raw_tid in valid_thumb_ids else None
        color = str(item.get("color") or "#3b82f6").strip()[:32]
        series_id = str(item.get("series_id") or "").strip() or None

        akey = normalize_alias_key(raw_title)
        if akey and (akey not in seen_alias_keys):
            if is_ignored or cname:
                upsert_course_alias(
                    db=db,
                    user=user,
                    raw_title=raw_title,
                    is_ignored=is_ignored,
                    course_name=cname,
                    lms_course_id=lms_cid,
                    thumbnail_id=tid,
                    color=color,
                    external_series_id=series_id,
                )
                seen_alias_keys.add(akey)
                aliases_saved += 1
                if is_ignored:
                    ignored_count += 1

        if not include_slot or not cname or item.get("is_moved_once"):
            continue

        s_day = str(item.get("school_day_of_week") or "")
        s_hhmm = str(item.get("school_start_time") or "")
        if s_day not in DAYS_ORDER or ":" not in s_hhmm:
            continue
        slot_time = hhmm_to_time(s_hhmm)
        dur = max(10, min(360, int(item.get("duration_minutes") or 50)))

        existing = (
            db.query(ScheduleSlot)
            .filter(
                ScheduleSlot.user_id == user.id,
                ScheduleSlot.day_of_week == s_day,
                ScheduleSlot.start_time == slot_time,
            )
            .first()
        )
        if existing:
            set_slot_course(existing, cname, tabs)
            existing.lms_course_id = lms_cid
            existing.thumbnail_id = tid
            existing.duration_minutes = dur
            existing.color = color
            existing.timezone = school_tz
            if series_id:
                existing.external_event_series_id = series_id
            slots_updated += 1
        else:
            db.add(
                ScheduleSlot(
                    user_id=user.id,
                    day_of_week=s_day,
                    start_time=slot_time,
                    timezone=school_tz,
                    duration_minutes=dur,
                    course_name=cname,
                    gradebook_sheet_tab=tabs.get(cname, ""),
                    lms_course_id=lms_cid,
                    thumbnail_id=tid,
                    color=color,
                    external_event_series_id=series_id,
                )
            )
            slots_created += 1

    db.commit()
    return {
        "aliases_saved": aliases_saved,
        "slots_created": slots_created,
        "slots_updated": slots_updated,
        "slots_deleted": slots_deleted,
        "ignored": ignored_count,
    }


def match_recording_to_live_calendar(
    rec_dt: datetime,
    calendar_events: Sequence[Dict[str, Any]],
    alias_by_key: Dict[str, CourseAlias],
    alias_by_series: Dict[str, CourseAlias],
    slots: Sequence[ScheduleSlot],
    thumbnails: Sequence[Dict[str, Any]],
    teacher_surname: str,
    school_admin_email: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Hybrid real-time matcher for `UploadPage`: matches a Zoom recording's timestamp against actual
    Google Calendar events on that exact date (catching rescheduled/moved lessons & substitutions!).
    """
    if not calendar_events:
        return None

    # Filter out ignored personal events (either explicitly ignored in CourseAlias, or not authored by
    # school_admin_email when school_admin_email is configured and no explicit CourseAlias exists)
    lesson_events: List[Dict[str, Any]] = []
    for ev in calendar_events:
        alias = alias_by_series.get(ev["series_id"]) or alias_by_key.get(ev["alias_key"])
        if alias:
            if alias.is_ignored:
                continue
        else:
            admin_check = is_event_from_school_admin(
                ev["creator_email"], ev["organizer_email"], school_admin_email
            )
            if admin_check is False:
                continue
        lesson_events.append(ev)

    if not lesson_events:
        return None

    early = timedelta(minutes=MATCH_EARLY_MINUTES)
    late = timedelta(minutes=MATCH_LATE_MINUTES)

    matched_ev: Optional[Dict[str, Any]] = None
    for i, ev in enumerate(lesson_events):
        start = ev["start_dt"] - early
        end = ev["end_dt"] + late
        if i + 1 < len(lesson_events):
            end = min(end, lesson_events[i + 1]["start_dt"] - early)
        if start <= rec_dt < end:
            matched_ev = ev
            break

    if not matched_ev:
        return None

    school_tz_name = settings.SCHOOL_TIMEZONE
    ev_school_dt = matched_ev["start_dt"].astimezone(safe_zoneinfo(school_tz_name))
    ev_day = ev_school_dt.strftime("%A")

    # 1. Saved CourseAlias
    alias = alias_by_series.get(matched_ev["series_id"]) or alias_by_key.get(matched_ev["alias_key"])
    if alias and not alias.is_ignored and alias.course_name:
        return {
            "event": matched_ev,
            "sched_dt": ev_school_dt,
            "timezone": school_tz_name,
            "course_name": alias.course_name,
            "lms_course_id": alias.lms_course_id,
            "thumbnail_id": alias.thumbnail_id,
            "matched_slot_id": None,
        }

    # 2. ScheduleSlot linked by external_event_series_id
    for s in slots:
        if s.external_event_series_id and s.external_event_series_id == matched_ev["series_id"]:
            return {
                "event": matched_ev,
                "sched_dt": ev_school_dt,
                "timezone": s.timezone or school_tz_name,
                "course_name": s.course_name,
                "lms_course_id": s.lms_course_id,
                "thumbnail_id": s.thumbnail_id,
                "matched_slot_id": s.id,
            }

    # 3. Heuristic parse + cross-match against teacher's existing ScheduleSlots (e.g. Monday lesson moved to Friday!)
    known_surnames = [
        s.course_name.split("/")[0].strip()
        for s in slots
        if len(s.course_name.split("/")) >= 3 and not re_search_days_hint(s.course_name.split("/")[0].strip())
    ]
    heur = parse_calendar_event_heuristic(
        raw_title=matched_ev["summary"],
        days_of_week=[ev_day],
        teacher_surname=teacher_surname,
        thumbnails=thumbnails,
        known_surnames=known_surnames,
        creator_email=matched_ev["creator_email"],
        organizer_email=matched_ev["organizer_email"],
        school_admin_email=school_admin_email,
    )
    if not heur["is_lesson"]:
        return None

    related_slot = _find_matching_existing_slot_by_content(heur, slots)
    if related_slot:
        return {
            "event": matched_ev,
            "sched_dt": ev_school_dt,
            "timezone": related_slot.timezone or school_tz_name,
            "course_name": related_slot.course_name,
            "lms_course_id": related_slot.lms_course_id,
            "thumbnail_id": related_slot.thumbnail_id or heur["thumbnail_id"],
            "matched_slot_id": related_slot.id,
        }

    return {
        "event": matched_ev,
        "sched_dt": ev_school_dt,
        "timezone": school_tz_name,
        "course_name": heur["course_name"],
        "lms_course_id": heur["lms_course_id"],
        "thumbnail_id": heur["thumbnail_id"],
        "matched_slot_id": None,
    }
