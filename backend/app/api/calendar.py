from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.youtube import safe_return_url
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    OAUTH_STATE_TTL_SECONDS,
    create_purpose_token,
    decode_purpose_token,
    get_current_user,
    require_admin,
)
from app.models.entities import CourseAlias, Thumbnail, User
from app.services.google_calendar_service import (
    apply_calendar_sync,
    build_calendar_oauth_url,
    build_weekly_sync_preview,
    calendar_feature_enabled,
    disconnect_google_calendar,
    exchange_calendar_oauth_code,
    get_effective_calendar_admin_email,
    get_valid_calendar_credentials,
    inspect_calendar_status,
    list_user_calendars,
    set_gemini_api_key,
    upsert_course_alias,
)
from app.services.google_oauth import MissingScopeError, pkce_state_fields, pkce_verifier_from_state
from app.services.lms_service import get_school_settings

router = APIRouter(prefix="/api/calendar", tags=["calendar"])
logger = logging.getLogger("videoitk.calendar_api")


def require_calendar_feature(user: User = Depends(get_current_user)) -> User:
    if not calendar_feature_enabled(user):
        raise HTTPException(status_code=403, detail="Синхронізація з Google Calendar поки недоступна")
    return user


def require_calendar_admin(user: User = Depends(require_admin)) -> User:
    """School-wide calendar settings: admin role AND the calendar feature flag."""
    return require_calendar_feature(user)


def _base_url(request: Request) -> str:
    return settings.PUBLIC_BASE_URL or str(request.base_url).rstrip("/")


def _redirect_uri(request: Request) -> str:
    return f"{_base_url(request)}/api/calendar/oauth/callback"


def _youtube_redirect_uri(request: Request) -> str:
    return f"{_base_url(request)}/api/youtube/oauth/callback"


def _status_payload(request: Request, db: Session, user: User) -> Dict[str, Any]:
    return inspect_calendar_status(
        user,
        db=db,
        redirect_uri_hint=_redirect_uri(request),
        youtube_redirect_uri_hint=_youtube_redirect_uri(request),
    )


class UpdateGeminiKeyRequest(BaseModel):
    api_key: str = Field(..., min_length=1, max_length=512)


class UpdateSchoolCalendarAdminRequest(BaseModel):
    calendar_admin_email: str = Field(default="", max_length=255)


class UpdateCalendarSettingsRequest(BaseModel):
    calendar_id: Optional[str] = Field(default=None, max_length=255)
    calendar_name: Optional[str] = Field(default=None, max_length=255)
    sync_enabled: Optional[bool] = None


class SyncPreviewRequest(BaseModel):
    week_offset: int = Field(default=0, ge=-8, le=8)
    use_ai: bool = True


class SyncApplyItem(BaseModel):
    raw_title: str = Field(..., min_length=1, max_length=255)
    series_id: Optional[str] = None
    school_day_of_week: str = ""
    school_start_time: str = ""
    duration_minutes: int = Field(default=50, ge=10, le=360)
    is_ignored: bool = False
    include_in_schedule: bool = True
    # A one-off moved occurrence: saves the alias but never becomes a weekly slot
    is_moved_once: bool = False
    course_name: str = Field(default="", max_length=255)
    lms_course_id: str = Field(default="", max_length=64)
    thumbnail_id: Optional[int] = None
    color: str = Field(default="#3b82f6", max_length=32)


class SyncApplyRequest(BaseModel):
    items: List[SyncApplyItem]
    # Slots whose calendar series has ended (from preview "removed_slots") that the teacher chose to delete
    delete_slot_ids: List[int] = Field(default_factory=list)


class AliasUpsertRequest(BaseModel):
    raw_title: str = Field(..., min_length=1, max_length=255)
    is_ignored: bool = False
    course_name: str = Field(default="", max_length=255)
    lms_course_id: str = Field(default="", max_length=64)
    thumbnail_id: Optional[int] = None
    color: str = Field(default="#3b82f6", max_length=32)


def serialize_alias(a: CourseAlias) -> Dict[str, Any]:
    return {
        "id": a.id,
        "alias_key": a.alias_key,
        "raw_title": a.raw_title,
        "external_series_id": a.external_series_id,
        "is_ignored": a.is_ignored,
        "course_name": a.course_name,
        "lms_course_id": a.lms_course_id,
        "thumbnail_id": a.thumbnail_id,
        "thumbnail_name": a.thumbnail.name if a.thumbnail else None,
        "color": a.color,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


@router.get("/status", summary="Is Google Calendar connected")
def calendar_status(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return _status_payload(request, db, user)


@router.put("/admin-email", summary="Email of the school calendars' owner")
def update_school_calendar_admin_email(
    req: UpdateSchoolCalendarAdminRequest,
    request: Request,
    user: User = Depends(require_calendar_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    cleaned = req.calendar_admin_email.strip().lower()
    if cleaned and "@" not in cleaned:
        raise HTTPException(status_code=400, detail="Введіть коректну email-адресу адміна календарів")
    ss = get_school_settings(db)
    ss.calendar_admin_email = cleaned
    ss.updated_by_user_id = user.id
    db.commit()
    return _status_payload(request, db, user)


@router.put(
    "/gemini-key",
    summary="Save the Gemini key",
    description="Stored encrypted.",
)
def update_gemini_key(
    req: UpdateGeminiKeyRequest,
    request: Request,
    user: User = Depends(require_calendar_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    set_gemini_api_key(db, req.api_key)
    return _status_payload(request, db, user)


@router.delete("/gemini-key", summary="Delete the Gemini key")
def remove_gemini_key(
    request: Request,
    user: User = Depends(require_calendar_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    set_gemini_api_key(db, "")
    return _status_payload(request, db, user)


@router.get(
    "/oauth/start",
    summary="Start connecting the calendar",
    description="Returns `auth_url`: open it in a browser within 10 minutes.",
)
def start_calendar_oauth(
    request: Request,
    frontend_return_url: str = Query(default="/settings"),
    user: User = Depends(require_calendar_feature),
) -> Dict[str, str]:
    redirect_uri = _redirect_uri(request)
    verifier, pkce = pkce_state_fields()
    state = create_purpose_token(
        "calendar_oauth_state",
        {"uid": user.id, "ret": safe_return_url(frontend_return_url), **pkce},
        OAUTH_STATE_TTL_SECONDS,
    )
    try:
        auth_url = build_calendar_oauth_url(redirect_uri=redirect_uri, state=state, code_verifier=verifier)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"auth_url": auth_url, "redirect_uri": redirect_uri}


@router.get(
    "/oauth/callback",
    summary="Return from Google (calendar)",
    description="Called by Google, not by a person. Protected by a signed `state`.",
)
def calendar_oauth_callback(
    request: Request,
    state: str = Query(...),
    code: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    payload = decode_purpose_token(state, "calendar_oauth_state")
    if not payload:
        raise HTTPException(
            status_code=400,
            detail="Посилання авторизації Google Calendar недійсне або прострочене. Спробуйте ще раз.",
        )
    try:
        uid = int(payload["uid"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Недійсний параметр state") from None

    ret = safe_return_url(str(payload.get("ret") or "/"))
    sep = "&" if "?" in ret else "?"

    if error or not code:
        logger.warning("Calendar OAuth: Google returned error=%r (no code: %s)", error, not code)
        return RedirectResponse(url=f"{ret}{sep}calendar=error")

    user = db.query(User).filter(User.id == uid).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if not calendar_feature_enabled(user):
        return RedirectResponse(url=f"{ret}{sep}calendar=error")

    try:
        exchange_calendar_oauth_code(
            db, user, code=code, redirect_uri=_redirect_uri(request), code_verifier=pkce_verifier_from_state(payload)
        )
    except MissingScopeError:
        logger.warning("Calendar OAuth: user %s did not grant the calendar scope", user.id)
        return RedirectResponse(url=f"{ret}{sep}calendar=scope")
    except Exception:
        logger.exception("Google Calendar OAuth code exchange failed")
        return RedirectResponse(url=f"{ret}{sep}calendar=error")

    return RedirectResponse(url=f"{ret}{sep}calendar=connected")


@router.delete("/disconnect", summary="Disconnect the calendar")
def disconnect_calendar_endpoint(
    request: Request,
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    disconnect_google_calendar(db, user)
    return _status_payload(request, db, user)


@router.get("/calendars", summary="My calendars")
def get_available_calendars(
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    creds = get_valid_calendar_credentials(user)
    if not creds:
        raise HTTPException(status_code=400, detail="Google Calendar не підключено")
    school_admin_email = get_effective_calendar_admin_email(db)
    try:
        calendars = list_user_calendars(creds, school_admin_email=school_admin_email)
    except Exception as exc:
        logger.exception("Failed to list Google Calendars")
        raise HTTPException(status_code=502, detail=f"Не вдалося завантажити список календарів: {exc}") from exc
    return {
        "calendars": calendars,
        "selected_calendar_id": user.google_calendar_id or "primary",
    }


@router.patch("/settings", summary="Sync settings")
def update_calendar_settings(
    req: UpdateCalendarSettingsRequest,
    request: Request,
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if req.calendar_id is not None and req.calendar_id.strip():
        user.google_calendar_id = req.calendar_id.strip()
    if req.calendar_name is not None:
        user.google_calendar_name = req.calendar_name.strip() or None
    if req.sync_enabled is not None:
        user.google_calendar_sync_enabled = bool(req.sync_enabled)
    db.commit()
    db.refresh(user)
    return _status_payload(request, db, user)


@router.post(
    "/sync-preview",
    summary="Show changes from the calendar",
    description="Saves nothing. `week_offset`: which week; `use_ai`: recognise events with Gemini.",
)
def calendar_sync_preview_endpoint(
    req: SyncPreviewRequest,
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        return build_weekly_sync_preview(db, user, week_offset=req.week_offset, use_ai=req.use_ai)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Google Calendar sync preview failed")
        raise HTTPException(status_code=502, detail=f"Помилка отримання подій із Google Calendar: {exc}") from exc


@router.get(
    "/pending",
    summary="How many changes wait this week",
    description="The number on the schedule page's badge. Any failure gives 0.",
)
def calendar_pending_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    How many events of the current week the sync popup would show (i.e. not "unchanged").
    Drives the red badge on the Schedule page. No Gemini call; any failure just means "no badge".
    """
    if not calendar_feature_enabled(user) or get_valid_calendar_credentials(user) is None:
        return {"pending": 0}
    try:
        preview = build_weekly_sync_preview(db, user, week_offset=0, use_ai=False)
    except Exception:
        logger.warning("Calendar pending check failed", exc_info=True)
        return {"pending": 0}
    changed = sum(1 for it in preview.get("items", []) if not it.get("unchanged"))
    return {"pending": changed + len(preview.get("removed_slots", []))}


@router.post("/sync-apply", summary="Apply the chosen changes to the schedule")
def calendar_sync_apply_endpoint(
    req: SyncApplyRequest,
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    raw_items = [it.model_dump() for it in req.items]
    summary = apply_calendar_sync(
        db=db,
        user=user,
        items=raw_items,
        delete_slot_ids=req.delete_slot_ids,
    )
    return summary


@router.get("/aliases", summary="Which event title means which course")
def list_course_aliases(
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    aliases = (
        db.query(CourseAlias)
        .filter(CourseAlias.user_id == user.id)
        .order_by(CourseAlias.is_ignored.asc(), CourseAlias.raw_title.asc())
        .all()
    )
    return {"aliases": [serialize_alias(a) for a in aliases]}


@router.post(
    "/aliases",
    summary="Bind an event title to a course",
    description="`is_ignored=true`: a personal event, skip it.",
)
def create_or_update_alias(
    req: AliasUpsertRequest,
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if not req.is_ignored and not req.course_name.strip():
        raise HTTPException(status_code=400, detail="Вкажіть назву курсу для YouTube або позначте подію як ігноровану")

    thumb_id = None
    if req.thumbnail_id is not None:
        t = (
            db.query(Thumbnail)
            .filter(
                Thumbnail.id == req.thumbnail_id,
                or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)),
            )
            .first()
        )
        thumb_id = t.id if t else None

    alias = upsert_course_alias(
        db=db,
        user=user,
        raw_title=req.raw_title,
        is_ignored=req.is_ignored,
        course_name=req.course_name,
        lms_course_id=req.lms_course_id,
        thumbnail_id=thumb_id,
        color=req.color,
    )
    db.commit()
    db.refresh(alias)
    return {"alias": serialize_alias(alias)}


@router.delete("/aliases/{alias_id}", summary="Delete a binding")
def delete_course_alias(
    alias_id: int,
    user: User = Depends(require_calendar_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    alias = (
        db.query(CourseAlias)
        .filter(CourseAlias.id == alias_id, CourseAlias.user_id == user.id)
        .first()
    )
    if not alias:
        raise HTTPException(status_code=404, detail="Еліас не знайдено")
    db.delete(alias)
    db.commit()
    return {"deleted": True}
