from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.youtube import safe_return_url
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    OAUTH_STATE_TTL_SECONDS,
    create_purpose_token,
    decode_purpose_token,
    get_current_user,
)
from app.models.entities import GradebookIgnoredLesson, User
from app.services.google_oauth import MissingScopeError, pkce_state_fields, pkce_verifier_from_state
from app.services.google_sheets_service import (
    EMPTY_REMINDERS,
    CellUpdate,
    GradebookError,
    ParsedTab,
    SheetsApiError,
    TopicUpdate,
    apply_gradebook_updates,
    auto_bind_obvious_tabs,
    bind_course_tab,
    bound_tab,
    build_autofill_preview,
    build_sheets_oauth_url,
    compute_gradebook_reminders,
    confident_tab,
    course_bindings,
    course_slots,
    debt_message,
    disconnect_google_sheets,
    exchange_sheets_oauth_code,
    extract_spreadsheet_id,
    get_parsed_tabs,
    get_valid_sheets_credentials,
    gradebook_autofill_enabled,
    gradebook_feature_enabled,
    ignored_lessons,
    inspect_gradebook_status,
    invalidate_cache,
    lesson_debts,
    list_spreadsheet_tabs,
    serialize_tab,
    spreadsheet_url,
    suggest_tabs_for_course,
    today_school,
    with_pending_edits,
)
from app.services.lms_service import resolve_topics_for_dates

router = APIRouter(prefix="/api/gradebook", tags=["gradebook"])
logger = logging.getLogger("videoitk.gradebook_api")

TOPIC_SUGGESTION_DAYS = 60
MAX_LABEL_LENGTH = 2000  # a date cell may hold a whole note: "02.12 (перенесено з понеділка 30.11)"


def require_gradebook_feature(user: User = Depends(get_current_user)) -> User:
    if not gradebook_feature_enabled(user):
        raise HTTPException(status_code=403, detail="Журнал оцінок поки недоступний")
    return user


def require_gradebook_autofill(user: User = Depends(require_gradebook_feature)) -> User:
    if not gradebook_autofill_enabled(user):
        raise HTTPException(status_code=403, detail="Авторозставляння оцінок недоступне")
    return user


def _redirect_uri(request: Request) -> str:
    base = settings.PUBLIC_BASE_URL or str(request.base_url).rstrip("/")
    return f"{base}/api/gradebook/oauth/callback"


def _gb_error(exc: GradebookError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


def _creds_or_400(user: User) -> Any:
    creds = get_valid_sheets_credentials(user)
    if creds is None:
        raise HTTPException(status_code=400, detail="Google Sheets не підключено — підключіть його в Налаштуваннях")
    return creds


def _sheet_or_400(user: User) -> str:
    sid = (user.google_sheets_id or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="Не вказано Google Таблицю журналу — додайте посилання в Налаштуваннях")
    return sid


def _google_error(exc: Exception) -> HTTPException:
    logger.warning("Google Sheets request failed: %s", exc)
    if isinstance(exc, SheetsApiError) and exc.status in (403, 404):
        return HTTPException(status_code=400, detail="Немає доступу до таблиці або її не знайдено")
    return HTTPException(status_code=502, detail="Google Sheets тимчасово недоступний, спробуйте ще раз")


# --- Status & OAuth --------------------------------------------------------------------------

@router.get("/status", summary="Is the gradebook connected")
def gradebook_status(request: Request, user: User = Depends(get_current_user)) -> Dict[str, Any]:
    return inspect_gradebook_status(user, redirect_uri_hint=_redirect_uri(request))


@router.get(
    "/oauth/start",
    summary="Start connecting Google Sheets",
    description="Returns `auth_url`: open it in a browser within 10 minutes.",
)
def start_gradebook_oauth(
    request: Request,
    frontend_return_url: str = Query(default="/settings"),
    user: User = Depends(require_gradebook_feature),
) -> Dict[str, str]:
    redirect_uri = _redirect_uri(request)
    verifier, pkce = pkce_state_fields()
    state = create_purpose_token(
        "gradebook_oauth_state",
        {"uid": user.id, "ret": safe_return_url(frontend_return_url), **pkce},
        OAUTH_STATE_TTL_SECONDS,
    )
    try:
        auth_url = build_sheets_oauth_url(redirect_uri=redirect_uri, state=state, code_verifier=verifier)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"auth_url": auth_url, "redirect_uri": redirect_uri}


@router.get(
    "/oauth/callback",
    summary="Return from Google (Sheets)",
    description="Called by Google, not by a person. Protected by a signed `state`.",
)
def gradebook_oauth_callback(
    request: Request,
    state: str = Query(...),
    code: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    payload = decode_purpose_token(state, "gradebook_oauth_state")
    if not payload:
        raise HTTPException(
            status_code=400,
            detail="Посилання авторизації Google Sheets недійсне або прострочене. Спробуйте ще раз.",
        )
    try:
        uid = int(payload["uid"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Недійсний параметр state") from None

    ret = safe_return_url(str(payload.get("ret") or "/"))
    sep = "&" if "?" in ret else "?"
    if error or not code:
        logger.warning("Gradebook OAuth: Google returned error=%r (no code: %s)", error, not code)
        return RedirectResponse(url=f"{ret}{sep}gradebook=error")

    user = db.query(User).filter(User.id == uid).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if not gradebook_feature_enabled(user):
        return RedirectResponse(url=f"{ret}{sep}gradebook=error")
    try:
        exchange_sheets_oauth_code(
            db, user, code=code, redirect_uri=_redirect_uri(request), code_verifier=pkce_verifier_from_state(payload)
        )
    except MissingScopeError:
        logger.warning("Gradebook OAuth: user %s did not grant the spreadsheets scope", user.id)
        return RedirectResponse(url=f"{ret}{sep}gradebook=scope")
    except Exception:
        logger.exception("Google Sheets OAuth code exchange failed")
        return RedirectResponse(url=f"{ret}{sep}gradebook=error")
    return RedirectResponse(url=f"{ret}{sep}gradebook=connected")


@router.delete("/disconnect", summary="Disconnect Google Sheets")
def disconnect_gradebook(
    request: Request,
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    disconnect_google_sheets(db, user)
    return inspect_gradebook_status(user, redirect_uri_hint=_redirect_uri(request))


# --- Spreadsheet & tabs ----------------------------------------------------------------------

class SpreadsheetRequest(BaseModel):
    spreadsheet_url_or_id: str = Field(..., min_length=1, max_length=512)


def _tabs_payload(db: Session, user: User, meta: Dict[str, Any]) -> Dict[str, Any]:
    titles = [t["title"] for t in meta["tabs"]]
    courses = []
    for course, b in course_bindings(db, user).items():
        scored = suggest_tabs_for_course(course, b["slots"], titles)
        courses.append(
            {
                "course_name": course,
                "sheet_tab": b["sheet_tab"],
                "tab_exists": b["sheet_tab"] in titles,
                "suggested_tab": confident_tab(scored) or (scored[0][0] if scored else None),
                "suggestions": [{"title": t, "score": s} for t, s in scored[:5]],
            }
        )
    return {
        "spreadsheet_id": user.google_sheets_id,
        "spreadsheet_title": meta["title"],
        "spreadsheet_url": spreadsheet_url(user.google_sheets_id),
        "tabs": meta["tabs"],
        "courses": courses,
    }


@router.put(
    "/spreadsheet",
    summary="Choose the gradebook spreadsheet",
    description="Takes a link or an ID. Obvious tabs are bound to courses automatically.",
)
def set_spreadsheet(
    req: SpreadsheetRequest,
    request: Request,
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    creds = _creds_or_400(user)
    try:
        sid = extract_spreadsheet_id(req.spreadsheet_url_or_id)
    except GradebookError as exc:
        raise _gb_error(exc) from exc
    try:
        meta = list_spreadsheet_tabs(user, creds, sid, refresh=True)
    except Exception as exc:
        raise _google_error(exc) from exc
    invalidate_cache(user.id)
    user.google_sheets_id = sid
    user.google_sheets_title = meta["title"] or None
    db.commit()
    bound = auto_bind_obvious_tabs(db, user, [t["title"] for t in meta["tabs"]])
    return {
        "status": inspect_gradebook_status(user, redirect_uri_hint=_redirect_uri(request)),
        "auto_bound": bound,
        **_tabs_payload(db, user, meta),
    }


@router.get(
    "/tabs",
    summary="Tabs of the spreadsheet",
    description="`refresh=true` reads them from Google again.",
)
def list_tabs(
    refresh: bool = False,
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    creds = _creds_or_400(user)
    sid = _sheet_or_400(user)
    try:
        meta = list_spreadsheet_tabs(user, creds, sid, refresh=refresh)
    except Exception as exc:
        raise _google_error(exc) from exc
    return _tabs_payload(db, user, meta)


class CourseTabRequest(BaseModel):
    course_name: str = Field(..., min_length=1, max_length=255)
    sheet_tab: str = Field(default="", max_length=255)


@router.put(
    "/course-tab",
    summary="Bind a tab to a course",
    description="An empty `sheet_tab` removes the binding.",
)
def set_course_tab(
    req: CourseTabRequest,
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    tab = req.sheet_tab.strip()
    if tab:
        creds = _creds_or_400(user)
        sid = _sheet_or_400(user)
        try:
            titles = [t["title"] for t in list_spreadsheet_tabs(user, creds, sid)["tabs"]]
        except Exception as exc:
            raise _google_error(exc) from exc
        if tab not in titles:
            raise HTTPException(status_code=400, detail=f"Вкладку «{tab}» не знайдено в таблиці")
    n = bind_course_tab(db, user, req.course_name.strip(), tab)
    if n == 0:
        raise HTTPException(status_code=404, detail="Курс не знайдено в розкладі")
    return {"course_name": req.course_name, "sheet_tab": tab, "slots_updated": n}


# --- Lesson view -----------------------------------------------------------------------------

def _focus_index(tab: ParsedTab, target: Optional[date]) -> int:
    if not tab.lessons:
        return -1
    target = target or today_school()
    dated = [(i, date.fromisoformat(lc.date_iso)) for i, lc in enumerate(tab.lessons) if lc.date_iso]
    if not dated:
        return 0
    exact = next((i for i, d in dated if d == target), None)
    if exact is not None:
        return exact
    past = [(i, d) for i, d in dated if d <= target]
    if past:
        return max(past, key=lambda x: x[1])[0]
    return min(dated, key=lambda x: x[1])[0]


@router.get(
    "/lesson-view",
    summary="A course's gradebook for a date",
    description="Without `target_date`: today's lesson, or the latest one before it.",
)
def lesson_view(
    course_name: str = Query(..., min_length=1, max_length=255),
    target_date: Optional[date] = None,
    refresh: bool = False,
    with_topics: bool = True,
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    creds = _creds_or_400(user)
    sid = _sheet_or_400(user)
    course_name = course_name.strip()
    slots = course_slots(db, user, course_name)
    try:
        meta = list_spreadsheet_tabs(user, creds, sid, refresh=refresh)
    except Exception as exc:
        raise _google_error(exc) from exc
    titles = [t["title"] for t in meta["tabs"]]
    scored = suggest_tabs_for_course(course_name, slots, titles)
    tab_title = bound_tab(slots)
    base = {
        "course_name": course_name,
        "spreadsheet_id": sid,
        "spreadsheet_title": meta["title"],
        "spreadsheet_url": spreadsheet_url(sid),
        "tabs": [t for t in meta["tabs"] if not t["is_service"]],
        "suggested_tab": confident_tab(scored) or (scored[0][0] if scored else None),
        "lms_course_id": next((s.lms_course_id for s in slots if s.lms_course_id), ""),
        "has_slots": bool(slots),
    }
    if not tab_title or tab_title not in titles:
        return {**base, "sheet_tab": tab_title, "tab_bound": False, "tab": None}

    try:
        tab = get_parsed_tabs(user, creds, sid, [tab_title], refresh=refresh).get(tab_title)
    except GradebookError as exc:
        raise _gb_error(exc) from exc
    except Exception as exc:
        raise _google_error(exc) from exc
    if tab is None:
        return {**base, "sheet_tab": tab_title, "tab_bound": False, "tab": None}

    ignored = ignored_lessons(db, user, tab_title)
    debts = [{**d, "course_name": course_name, "message": debt_message(d)} for d in lesson_debts(tab, slots, ignored)]

    topic_suggestions: Dict[str, str] = {}
    if with_topics:
        today = today_school()
        empty = [
            date.fromisoformat(lc.date_iso)
            for lc in tab.lessons
            if lc.date_iso
            and not lc.topic.strip()
            and today - timedelta(days=TOPIC_SUGGESTION_DAYS) <= date.fromisoformat(lc.date_iso) <= today
        ]
        if empty:
            try:
                topic_suggestions = resolve_topics_for_dates(db, user, course_name, base["lms_course_id"], empty)
            except Exception:
                logger.exception("Topic suggestions failed for %s", course_name)

    return {
        **base,
        "sheet_tab": tab_title,
        "tab_bound": True,
        "tab": serialize_tab(tab),
        "focus_index": _focus_index(tab, target_date),
        "topic_suggestions": topic_suggestions,
        "ignored_dates": sorted(ignored),
        "debts": debts,
        "today": today_school().isoformat(),
    }


# --- Writing ---------------------------------------------------------------------------------

class TopicUpdateIn(BaseModel):
    class_col: int = Field(..., ge=3)
    date_label: str = Field(..., max_length=MAX_LABEL_LENGTH)
    topic: str = Field(default="", max_length=500)


class CellUpdateIn(BaseModel):
    row_idx: int = Field(..., ge=0)
    class_col: int = Field(..., ge=3)
    date_label: str = Field(..., max_length=MAX_LABEL_LENGTH)
    student_name: str = Field(..., max_length=255)
    attended: Optional[bool] = None
    class_grade: Optional[int] = Field(default=None, ge=1, le=5)
    extra_grade: Optional[int] = Field(default=None, ge=1, le=5)


class TabsUpdateRequest(BaseModel):
    course_name: str = Field(default="", max_length=255)
    sheet_tab: str = Field(..., min_length=1, max_length=255)
    topic_updates: List[TopicUpdateIn] = Field(default_factory=list, max_length=200)
    cell_updates: List[CellUpdateIn] = Field(default_factory=list, max_length=2000)


def _to_cell_update(c: CellUpdateIn) -> CellUpdate:
    # Only the fields the client actually sent change; an explicit null clears a grade
    sent = c.model_fields_set
    cu = CellUpdate(row_idx=c.row_idx, class_col=c.class_col, date_label=c.date_label, student_name=c.student_name)
    if "attended" in sent and c.attended is not None:
        cu.attended = c.attended
    if "class_grade" in sent:
        cu.class_grade = c.class_grade
    if "extra_grade" in sent:
        cu.extra_grade = c.extra_grade
    return cu


@router.post(
    "/tabs/update",
    summary="Write grades, attendance and topics",
    description="Writes straight to Google Sheets. Only the fields sent are changed; `null` clears a grade.",
)
def update_tab(
    req: TabsUpdateRequest,
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    creds = _creds_or_400(user)
    sid = _sheet_or_400(user)
    try:
        n = apply_gradebook_updates(
            user,
            creds,
            sid,
            req.sheet_tab,
            [TopicUpdate(class_col=t.class_col, date_label=t.date_label, topic=t.topic) for t in req.topic_updates],
            [_to_cell_update(c) for c in req.cell_updates],
        )
    except GradebookError as exc:
        raise _gb_error(exc) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise _google_error(exc) from exc
    return {"saved": True, "requests": n}


class AutofillPreviewRequest(BaseModel):
    sheet_tab: str = Field(..., min_length=1, max_length=255)
    course_name: str = Field(default="", max_length=255)
    lms_course_id: str = Field(default="", max_length=64)
    lesson_dates: List[str] = Field(default_factory=list, max_length=60)
    mark_all_present_if_unmarked: bool = False
    fill_extra: bool = False
    fill_topics: bool = False
    default_grade: int = Field(default=5, ge=1, le=5)
    pending_edits: List[CellUpdateIn] = Field(default_factory=list, max_length=2000)  # entered, not saved yet


@router.post(
    "/autofill-preview",
    summary="Suggest grades for several lessons",
    description="Writes nothing, only returns suggestions.",
)
def autofill_preview(
    req: AutofillPreviewRequest,
    user: User = Depends(require_gradebook_autofill),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    creds = _creds_or_400(user)
    sid = _sheet_or_400(user)
    try:
        tab = get_parsed_tabs(user, creds, sid, [req.sheet_tab], refresh=True).get(req.sheet_tab)
    except GradebookError as exc:
        raise _gb_error(exc) from exc
    except Exception as exc:
        raise _google_error(exc) from exc
    if tab is None:
        raise HTTPException(status_code=404, detail=f"Вкладку «{req.sheet_tab}» не знайдено")

    today = today_school()
    cells = build_autofill_preview(
        with_pending_edits(tab, [_to_cell_update(c) for c in req.pending_edits]),
        req.lesson_dates,
        mark_all_present_if_unmarked=req.mark_all_present_if_unmarked,
        fill_extra=req.fill_extra,
        default_grade=req.default_grade,
        today=today,
    )
    topics: List[Dict[str, Any]] = []
    if req.fill_topics:
        wanted = set(req.lesson_dates)
        empty = [
            lc
            for lc in tab.lessons
            if lc.date_iso
            and (lc.date_iso in wanted or lc.date_label in wanted)
            and not lc.topic.strip()
            and date.fromisoformat(lc.date_iso) <= today
        ]
        if empty:
            found = resolve_topics_for_dates(
                db, user, req.course_name, req.lms_course_id, [date.fromisoformat(lc.date_iso or "") for lc in empty]
            )
            for lc in empty:
                if lc.date_iso in found:
                    topics.append(
                        {"class_col": lc.class_col, "date_label": lc.date_label, "topic": found[lc.date_iso], "source": "autofill"}
                    )
    return {"sheet_tab": req.sheet_tab, "cell_proposals": cells, "topic_proposals": topics}


# --- Reminders & ignored dates ---------------------------------------------------------------

@router.get("/reminders", summary="Lessons not filled in yet")
def reminders(
    refresh: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if not gradebook_feature_enabled(user):
        return dict(EMPTY_REMINDERS)
    return compute_gradebook_reminders(db, user, refresh=refresh)


class IgnoreDateRequest(BaseModel):
    sheet_tab: str = Field(..., min_length=1, max_length=255)
    lesson_key: str = Field(..., min_length=1, max_length=32)  # ISO date, or the sheet label if unresolved


@router.post("/ignore-date", summary="Mark that there was no lesson")
def ignore_date(
    req: IgnoreDateRequest,
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    exists = (
        db.query(GradebookIgnoredLesson)
        .filter(
            GradebookIgnoredLesson.user_id == user.id,
            GradebookIgnoredLesson.sheet_tab == req.sheet_tab,
            GradebookIgnoredLesson.date_label == req.lesson_key,
        )
        .first()
    )
    if not exists:
        db.add(GradebookIgnoredLesson(user_id=user.id, sheet_tab=req.sheet_tab, date_label=req.lesson_key))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return {"ignored_dates": sorted(ignored_lessons(db, user, req.sheet_tab))}


@router.delete("/ignore-date", summary="Remove the 'no lesson' mark")
def unignore_date(
    sheet_tab: str = Query(..., min_length=1, max_length=255),
    lesson_key: str = Query(..., min_length=1, max_length=32),
    user: User = Depends(require_gradebook_feature),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    db.query(GradebookIgnoredLesson).filter(
        GradebookIgnoredLesson.user_id == user.id,
        GradebookIgnoredLesson.sheet_tab == sheet_tab,
        GradebookIgnoredLesson.date_label == lesson_key,
    ).delete()
    db.commit()
    return {"ignored_dates": sorted(ignored_lessons(db, user, sheet_tab))}
