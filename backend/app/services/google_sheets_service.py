"""
Teacher gradebook in Google Sheets: one spreadsheet per teacher, one tab per group / individual student.

Tab layout (rows/columns are found dynamically, these are the defaults):
  row 2  "Теми"   lesson topic, merged over the lesson's two columns
  rows 3-4 "Дати" lesson date "DD.MM", merged 2x2
  row 5  headers: A "№", B "Загальний бал" (a SUM formula: never written), C "ПІБ учня", then "class" / "extra"
  rows 6+ students, until the first empty name in column C
Attendance is a green background on the student's "class" cell; grades are integers 1..5.

Writes go through one spreadsheets.batchUpdate with field masks limited to `userEnteredValue` and
`userEnteredFormat.backgroundColor`, so borders, number formats and formulas around are never touched.
"""
from __future__ import annotations

import copy
import difflib
import json
import logging
import math
import re
import threading
import time as time_mod
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote

from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.features import GRADEBOOK, GRADEBOOK_AUTOFILL, feature_enabled
from app.core.secret_store import (
    delete_user_sheets_token,
    get_google_client_secret,
    get_user_sheets_token,
    save_user_sheets_token,
)
from app.models.entities import GradebookIgnoredLesson, ScheduleSlot, UploadRecord, User
from app.services.google_oauth import fetch_credentials
from app.services.lms_service import decode_jwt_payload_unverified, extract_lesson_topic
from app.services.schedule_matcher import DAYS_ORDER, safe_zoneinfo

logger = logging.getLogger("videoitk.gradebook")

SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
# openid + email only to show which Google account is connected
SHEETS_SCOPES = [SHEETS_SCOPE, "openid", "https://www.googleapis.com/auth/userinfo.email"]
REQUIRED_SHEETS_SCOPES = [SHEETS_SCOPE]

SERVICE_TAB_NAMES = {"навігація", "навигация", "navigation"}
SHEETS_API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
SHEETS_TIMEOUT_SECONDS = (10, 60)  # connect, read
GRID_ROWS = 50  # header (~5 rows) + students; archive notes further down are never read
FIRST_GRID_ROWS = 20  # enough for most groups; a longer list of students is read again up to GRID_ROWS
MAX_GRID_COLS = 702  # ZZ, when the tab's size is unknown
GRID_TABS_PER_REQUEST = 4  # grid data is heavy: only these tabs are held in memory as raw JSON at once
CACHE_TTL_SECONDS = 60
REMINDER_WINDOW_DAYS = 30
DEFAULT_GREEN = {"red": 0.4157, "green": 0.6588, "blue": 0.3098}  # #6aa84f
WHITE = {"red": 1.0, "green": 1.0, "blue": 1.0}
MIN_GRADE, MAX_GRADE = 1, 5
FIRST_LESSON_COL = 3  # column D
NAME_COL = 2  # column C


# --- Feature flags ---------------------------------------------------------------------------

def gradebook_feature_enabled(user: User) -> bool:
    """The gradebook is still being tested: the superadmin opens it per account in «Керування»."""
    return feature_enabled(user, GRADEBOOK)


def gradebook_autofill_enabled(user: User) -> bool:
    """Bulk autofill of grades: opened separately from the gradebook, and only together with it."""
    return feature_enabled(user, GRADEBOOK_AUTOFILL)


class GradebookError(Exception):
    """A problem to show to the teacher as is (HTTP 400/409)."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


# --- OAuth -----------------------------------------------------------------------------------

def _client_config(redirect_uri: str) -> Dict[str, Any]:
    cs = get_google_client_secret()
    if not cs:
        raise ValueError("Google OAuth не налаштовано на сервері")
    inner = cs.get("web") or cs.get("installed")
    if not inner:
        raise ValueError("Невірний формат client_secret.json (очікується об'єкт 'web' або 'installed')")
    return {"web": {**inner, "redirect_uris": [redirect_uri]}}


def build_sheets_oauth_url(redirect_uri: str, state: str, code_verifier: str) -> str:
    flow = Flow.from_client_config(
        _client_config(redirect_uri), scopes=SHEETS_SCOPES, state=state, code_verifier=code_verifier
    )
    flow.redirect_uri = redirect_uri
    auth_url, _ = flow.authorization_url(access_type="offline", prompt="consent")
    return auth_url


def exchange_sheets_oauth_code(db: Session, user: User, code: str, redirect_uri: str, code_verifier: str) -> None:
    flow = Flow.from_client_config(_client_config(redirect_uri), scopes=SHEETS_SCOPES, code_verifier=code_verifier)
    flow.redirect_uri = redirect_uri
    creds = fetch_credentials(flow, code, REQUIRED_SHEETS_SCOPES)
    save_user_sheets_token(user.id, json.loads(creds.to_json()))
    email = None
    id_token = getattr(creds, "id_token", None)
    if isinstance(id_token, str):
        email = (decode_jwt_payload_unverified(id_token) or {}).get("email")
    user.google_sheets_email = str(email) if email else None
    db.commit()
    invalidate_cache(user.id)


def get_valid_sheets_credentials(user: User) -> Optional[Credentials]:
    token_info = get_user_sheets_token(user.id)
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
        creds = Credentials.from_authorized_user_info(token_copy, SHEETS_SCOPES)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                save_user_sheets_token(user.id, json.loads(creds.to_json()))
            else:
                return None
        return creds
    except Exception:
        logger.exception("Failed to load/refresh Google Sheets credentials for user %s", user.id)
        return None


def disconnect_google_sheets(db: Session, user: User) -> None:
    delete_user_sheets_token(user.id)
    user.google_sheets_id = ""
    user.google_sheets_title = None
    user.google_sheets_email = None
    db.commit()
    invalidate_cache(user.id)


def spreadsheet_url(spreadsheet_id: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit" if spreadsheet_id else ""


def inspect_gradebook_status(
    user: User, db: Optional[Session] = None, redirect_uri_hint: Optional[str] = None
) -> Dict[str, Any]:
    if not gradebook_feature_enabled(user):
        return {"feature_enabled": False, "autofill_enabled": False, "connected": False}
    # Only the token file is checked here (no refresh): this runs on every /api/auth/me
    connected = get_user_sheets_token(user.id) is not None
    sid = (user.google_sheets_id or "").strip()
    return {
        "feature_enabled": True,
        "autofill_enabled": gradebook_autofill_enabled(user),
        "connected": connected,
        "has_client_secret": get_google_client_secret() is not None,
        "spreadsheet_id": sid if connected else "",
        "spreadsheet_title": user.google_sheets_title if connected and sid else None,
        "spreadsheet_url": spreadsheet_url(sid) if connected else "",
        "account_email": user.google_sheets_email if connected else None,
        "redirect_uri_hint": redirect_uri_hint,
    }


# --- Spreadsheet link ------------------------------------------------------------------------

_SHEET_URL_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]{20,})")
_SHEET_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{20,}$")


def extract_spreadsheet_id(url_or_id: str) -> str:
    s = (url_or_id or "").strip()
    m = _SHEET_URL_RE.search(s)
    if m:
        return m.group(1)
    if _SHEET_ID_RE.match(s):
        return s
    raise GradebookError("Не вдалося розпізнати посилання на Google Таблицю (очікується https://docs.google.com/spreadsheets/d/...)")


# --- Reading (short in-memory cache) ---------------------------------------------------------

_cache_lock = threading.Lock()
# One grid read at a time: the server has little memory, and the page asks for the same tabs in several
# requests at once, so the second one waits and then takes the result of the first from the cache
_grid_lock = threading.Lock()
# (user_id, spreadsheet_id, key) -> (read_at, value); key is "__tabs__" or a tab title
_cache: Dict[Tuple[int, str, str], Tuple[float, Any]] = {}


def invalidate_cache(user_id: int, spreadsheet_id: Optional[str] = None) -> None:
    with _cache_lock:
        for k in [k for k in _cache if k[0] == user_id and (spreadsheet_id is None or k[1] == spreadsheet_id)]:
            _cache.pop(k, None)


def _cache_get(key: Tuple[int, str, str], not_before: Optional[float] = None) -> Any:
    """A value younger than the TTL; with `not_before`, only one read from Google after that moment."""
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time_mod.monotonic() - hit[0] < CACHE_TTL_SECONDS and (not_before is None or hit[0] >= not_before):
            return hit[1]
    return None


def _cache_put(key: Tuple[int, str, str], value: Any, read_at: Optional[float] = None) -> None:
    now = time_mod.monotonic()
    with _cache_lock:
        for k in [k for k, (at, _) in _cache.items() if now - at >= CACHE_TTL_SECONDS]:
            del _cache[k]  # expired tabs of other teachers must not pile up in memory
        _cache[key] = (now if read_at is None else read_at, value)


class SheetsApiError(Exception):
    """Google answered a Sheets request with an error."""

    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


def _sheets_call(
    creds: Credentials,
    method: str,
    spreadsheet_id: str,
    suffix: str = "",
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    A Sheets REST call. Plain HTTP on purpose: the first request through googleapiclient costs about 70 MB
    of memory, and the whole app has to fit into 256 MB.
    """
    with AuthorizedSession(creds) as session:
        res = session.request(
            method,
            f"{SHEETS_API_URL}/{quote(spreadsheet_id, safe='')}{suffix}",
            params={"prettyPrint": "false", **(params or {})},
            json=body,
            timeout=SHEETS_TIMEOUT_SECONDS,
        )
        if res.status_code >= 400:
            try:
                message = str(res.json()["error"]["message"])
            except (ValueError, KeyError, TypeError):
                message = res.reason or ""
            raise SheetsApiError(res.status_code, message[:300])
        data: Dict[str, Any] = res.json()
        return data


def quote_tab(title: str) -> str:
    return "'" + title.replace("'", "''") + "'"


def is_service_tab(title: str) -> bool:
    return title.strip().lower() in SERVICE_TAB_NAMES


def fetch_spreadsheet_meta(creds: Credentials, spreadsheet_id: str) -> Dict[str, Any]:
    """{"title": ..., "tabs": [{"sheet_id", "title", "index", "is_service"}]} without hidden tabs."""
    res = _sheets_call(
        creds,
        "GET",
        spreadsheet_id,
        params={"fields": "properties.title,sheets.properties(sheetId,title,index,hidden,gridProperties.columnCount)"},
    )
    tabs = []
    for sh in res.get("sheets") or []:
        p = sh.get("properties") or {}
        if p.get("hidden"):
            continue
        title = str(p.get("title") or "")
        tabs.append(
            {
                "sheet_id": int(p.get("sheetId") or 0),
                "title": title,
                "index": int(p.get("index") or 0),
                "column_count": int((p.get("gridProperties") or {}).get("columnCount") or 0),
                "is_service": is_service_tab(title),
            }
        )
    tabs.sort(key=lambda t: t["index"])
    return {"title": str((res.get("properties") or {}).get("title") or ""), "tabs": tabs}


def list_spreadsheet_tabs(user: User, creds: Credentials, spreadsheet_id: str, refresh: bool = False) -> Dict[str, Any]:
    key = (user.id, spreadsheet_id, "__tabs__")
    if not refresh:
        hit = _cache_get(key)
        if hit is not None:
            return hit
    meta = fetch_spreadsheet_meta(creds, spreadsheet_id)
    _cache_put(key, meta)
    return meta


GRID_FIELDS = (
    "sheets(properties(sheetId,title),merges,"
    "data(startRow,startColumn,rowData.values(formattedValue,effectiveValue,"
    "effectiveFormat.backgroundColor)))"
)


def column_letter(n: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA."""
    out = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def grid_range(title: str, column_count: int = 0, rows: int = GRID_ROWS) -> str:
    cols = min(column_count, MAX_GRID_COLS) if column_count > 0 else MAX_GRID_COLS
    return f"{quote_tab(title)}!A1:{column_letter(cols)}{rows}"


def fetch_tabs_grid(
    creds: Credentials, spreadsheet_id: str, tab_titles: Sequence[str], column_counts: Dict[str, int], rows: int
) -> Dict[str, Dict[str, Any]]:
    """Raw grid JSON of the first `rows` rows of several tabs: {title: sheet_json}."""
    res = _sheets_call(
        creds,
        "GET",
        spreadsheet_id,
        params={
            "ranges": [grid_range(t, column_counts.get(t, 0), rows) for t in tab_titles],
            "includeGridData": "true",
            "fields": GRID_FIELDS,
        },
    )
    return {str((sh.get("properties") or {}).get("title") or ""): sh for sh in res.get("sheets") or []}


def _read_tabs(
    creds: Credentials, spreadsheet_id: str, tab_titles: Sequence[str], column_counts: Dict[str, int]
) -> Dict[str, "ParsedTab"]:
    """
    Reads FIRST_GRID_ROWS rows, and up to GRID_ROWS only for the tabs whose list of students did not end
    there: the empty name that ends the list must itself be among the rows we have read.
    """
    today = today_school()
    out: Dict[str, ParsedTab] = {}
    todo = list(tab_titles)
    for rows in (FIRST_GRID_ROWS, GRID_ROWS):
        if not todo:
            break
        raw = fetch_tabs_grid(creds, spreadsheet_id, todo, column_counts, rows)
        longer: List[str] = []
        for t in todo:
            sheet = raw.pop(t, None)
            if sheet is None:
                continue
            tab = parse_gradebook_tab(sheet, today=today)
            if rows < GRID_ROWS and tab.first_student_row + len(tab.students) >= rows:
                longer.append(t)
            else:
                out[t] = tab
        todo = longer
    return out


def get_parsed_tabs(
    user: User, creds: Credentials, spreadsheet_id: str, tab_titles: Sequence[str], refresh: bool = False
) -> Dict[str, "ParsedTab"]:
    """With `refresh`, every tab was read from Google after this call began."""
    not_before = time_mod.monotonic() if refresh else None
    out: Dict[str, ParsedTab] = {}

    def take_cached(titles: Iterable[str]) -> List[str]:
        missing = []
        for t in titles:
            hit = _cache_get((user.id, spreadsheet_id, t), not_before)
            if hit is None:
                missing.append(t)
            else:
                out[t] = hit
        return missing

    missing = take_cached(dict.fromkeys(t for t in tab_titles if t))
    if not missing:
        return out
    meta = list_spreadsheet_tabs(user, creds, spreadsheet_id)
    counts = {t["title"]: int(t.get("column_count") or 0) for t in meta["tabs"]}
    for i in range(0, len(missing), GRID_TABS_PER_REQUEST):
        with _grid_lock:
            chunk = take_cached(missing[i : i + GRID_TABS_PER_REQUEST])  # another request may have just read them
            if not chunk:
                continue
            read_at = time_mod.monotonic()
            for t, tab in _read_tabs(creds, spreadsheet_id, chunk, counts).items():
                _cache_put((user.id, spreadsheet_id, t), tab, read_at)
                out[t] = tab
    return out


# --- Parsing ---------------------------------------------------------------------------------

@dataclass(slots=True)
class LessonColumn:
    class_col: int
    extra_col: Optional[int]
    date_label: str
    date_iso: Optional[str]
    topic: str
    topic_col: int  # top-left cell of the (merged) topic range


@dataclass(slots=True)
class StudentCell:
    attended: bool = False
    class_grade: Optional[int] = None
    class_raw: str = ""  # a value that is not 1..5: shown read-only, never overwritten implicitly
    extra_grade: Optional[int] = None
    extra_raw: str = ""


@dataclass(slots=True)
class StudentRow:
    row_idx: int
    number: str
    name: str
    total_score: str
    cells: Dict[int, StudentCell] = field(default_factory=dict)  # by LessonColumn.class_col

    def grades(self) -> List[int]:
        out: List[int] = []
        for c in self.cells.values():
            out += [g for g in (c.class_grade, c.extra_grade) if g is not None]
        return out

    def average(self) -> Optional[float]:
        g = self.grades()
        return sum(g) / len(g) if g else None


@dataclass
class ParsedTab:
    title: str
    sheet_id: int
    topic_row: int
    date_row: int
    header_row: int
    first_student_row: int
    lessons: List[LessonColumn]
    students: List[StudentRow]
    green: Dict[str, float]

    def lesson_by_col(self, class_col: int) -> Optional[LessonColumn]:
        return next((lc for lc in self.lessons if lc.class_col == class_col), None)

    def student_by_row(self, row_idx: int) -> Optional[StudentRow]:
        return next((s for s in self.students if s.row_idx == row_idx), None)


def today_school() -> date:
    return datetime.now(safe_zoneinfo(settings.SCHOOL_TIMEZONE)).date()


def _cell_text(cell: Optional[Dict[str, Any]]) -> str:
    if not cell:
        return ""
    v = cell.get("formattedValue")
    if v is None:
        ev = cell.get("effectiveValue") or {}
        v = ev.get("stringValue", ev.get("numberValue"))
    return str(v).strip() if v is not None else ""


def _bg(cell: Optional[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    if not cell:
        return None
    for fmt_key in ("effectiveFormat", "userEnteredFormat"):
        bg = (cell.get(fmt_key) or {}).get("backgroundColor")
        if isinstance(bg, dict):
            # The API omits colour channels that are 0
            return {k: float(bg.get(k, 0.0)) for k in ("red", "green", "blue")}
    return None


def is_green_background(bg: Optional[Dict[str, float]]) -> bool:
    if not bg:
        return False
    r, g, b = bg.get("red", 0.0), bg.get("green", 0.0), bg.get("blue", 0.0)
    return g >= 0.35 and g > r + 0.08 and g > b + 0.08


def _grade_of(cell: Optional[Dict[str, Any]]) -> Tuple[Optional[int], str]:
    """(grade 1..5, "") or (None, raw text of a non-standard value) or (None, "") for an empty cell."""
    if not cell:
        return None, ""
    ev = cell.get("effectiveValue") or {}
    text = _cell_text(cell)
    num: Optional[float] = None
    if "numberValue" in ev:
        num = float(ev["numberValue"])
    elif text:
        try:
            num = float(text.replace(",", "."))
        except ValueError:
            num = None
    if num is not None and num.is_integer() and MIN_GRADE <= int(num) <= MAX_GRADE:
        return int(num), ""
    if ev.get("boolValue") is False:
        return None, ""
    return None, text


_DATE_LABEL_RE = re.compile(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?")


# A sheet's first lesson is in the past or at most this far ahead (a group that starts soon)
FIRST_DATE_LOOKAHEAD_DAYS = 60


def _first_label_year(dd: int, mm: int, today: date) -> int:
    """The latest year that puts DD.MM no later than today + lookahead (a summer course from June too)."""
    limit = today + timedelta(days=FIRST_DATE_LOOKAHEAD_DAYS)
    for y in (today.year + 1, today.year, today.year - 1):
        try:
            if date(y, mm, dd) <= limit:
                return y
        except ValueError:  # 29.02 in a non-leap year
            continue
    return today.year - 1


# A date this far before the previous one starts the next year (December -> January); a smaller step
# back is a repeated or out-of-order column ("29.12" after "30.12"), not a new year
YEAR_ROLLOVER_GAP_DAYS = 60
_SEMESTER_RE = re.compile(r"(осінь|осень|весна|зима|літо|лето)\s*(\d{4})", re.IGNORECASE)


def semester_year(banner: str) -> Optional[Tuple[str, int]]:
    """"ОСІНЬ 2025" -> ("осінь", 2025)."""
    m = _SEMESTER_RE.search(banner or "")
    return (m.group(1).lower(), int(m.group(2))) if m else None


def _year_from_semester(sem: Tuple[str, int], mm: int) -> int:
    season, year = sem
    # Autumn 2025 runs September..December 2025 (a January lesson in it belongs to 2026);
    # spring / winter / summer 2026 are all in 2026
    if season in ("осінь", "осень") and mm < 7:
        return year + 1
    return year


FILLED_FUTURE_TOLERANCE_DAYS = 7


def _walk_label_dates(
    labels: Sequence[str],
    today: date,
    semesters: Sequence[Optional[Tuple[str, int]]],
    start_year: Optional[int],
) -> List[Optional[date]]:
    out: List[Optional[date]] = []
    year: Optional[int] = None
    prev: Optional[date] = None
    for i, label in enumerate(labels):
        m = _DATE_LABEL_RE.search(label or "")
        if not m:
            out.append(None)
            continue
        dd, mm, yy = int(m.group(1)), int(m.group(2)), m.group(3)
        sem = semesters[i] if i < len(semesters) else None
        try:
            if yy:
                d = date(int(yy) + (2000 if len(yy) == 2 else 0), mm, dd)
            elif sem is not None:
                d = date(_year_from_semester(sem, mm), mm, dd)
            else:
                if year is None:
                    year = start_year if start_year is not None else _first_label_year(dd, mm, today)
                d = date(year, mm, dd)
                if prev is not None and (prev - d).days > YEAR_ROLLOVER_GAP_DAYS:
                    d = date(year + 1, mm, dd)
        except ValueError:
            out.append(None)
            continue
        year = d.year
        prev = d
        out.append(d)
    return out


def resolve_label_dates(
    labels: Sequence[str],
    today: date,
    semesters: Optional[Sequence[Optional[Tuple[str, int]]]] = None,
    filled: Optional[Sequence[bool]] = None,
) -> List[Optional[date]]:
    """
    "DD.MM" labels left to right -> dates.

    `semesters[i]` is set on the first lesson after a semester banner ("ОСІНЬ 2025") and fixes the year
    from there on. Each next lesson keeps the previous year and moves to the next one only when the date
    jumps back by more than YEAR_ROLLOVER_GAP_DAYS (December -> January).

    The lessons before the first banner (often the whole tab) get the latest start year that
    - does not put the first lesson far in the future (a group may start soon),
    - ends them before the first semester with a banner,
    - keeps every lesson already filled in (`filled[i]`: attendance or a grade) in the past.
    """
    sems = list(semesters or [])
    first_anchor = next((i for i, x in enumerate(sems) if x), None)
    prefix_end = first_anchor if first_anchor is not None else len(labels)
    lookahead = today + timedelta(days=FIRST_DATE_LOOKAHEAD_DAYS)
    filled_limit = today + timedelta(days=FILLED_FUTURE_TOLERANCE_DAYS)

    for y in (today.year + 1, today.year, today.year - 1, today.year - 2):
        ds = _walk_label_dates(labels, today, sems, y)
        prefix = [d for d in ds[:prefix_end] if d]
        if not prefix:
            return ds
        if prefix[0] > lookahead:
            continue
        anchored = next((d for d in ds[prefix_end:] if d), None)
        if anchored is not None and prefix[-1] >= anchored:
            continue
        if filled:
            last_filled = max((d for d, f in zip(ds, filled, strict=False) if d and f), default=None)
            if last_filled is not None and last_filled > filled_limit:
                continue
        return ds
    return _walk_label_dates(labels, today, sems, None)


def _find_row(rows: List[List[Optional[Dict[str, Any]]]], pred: Any, fallback: int, limit: int = 8) -> int:
    for i, row in enumerate(rows[:limit]):
        if pred(row):
            return i
    return fallback


def parse_gradebook_tab(sheet: Dict[str, Any], today: Optional[date] = None) -> ParsedTab:
    today = today or today_school()
    props = sheet.get("properties") or {}
    data = (sheet.get("data") or [{}])[0] or {}
    r0, c0 = int(data.get("startRow") or 0), int(data.get("startColumn") or 0)
    if r0 or c0:
        raise GradebookError("Неочікуваний діапазон даних вкладки")
    rows: List[List[Optional[Dict[str, Any]]]] = [list((rd or {}).get("values") or []) for rd in data.get("rowData") or []]

    def cell(r: int, c: int) -> Optional[Dict[str, Any]]:
        if 0 <= r < len(rows) and 0 <= c < len(rows[r]):
            return rows[r][c]
        return None

    merges = sheet.get("merges") or []

    def merge_origin(r: int, c: int) -> Tuple[int, int]:
        for m in merges:
            if (
                int(m.get("startRowIndex", 0)) <= r < int(m.get("endRowIndex", 0))
                and int(m.get("startColumnIndex", 0)) <= c < int(m.get("endColumnIndex", 0))
            ):
                return int(m.get("startRowIndex", 0)), int(m.get("startColumnIndex", 0))
        return r, c

    def merged_text(r: int, c: int) -> str:
        return _cell_text(cell(*merge_origin(r, c)))

    def c_text(row: List[Optional[Dict[str, Any]]]) -> str:
        return _cell_text(row[NAME_COL] if len(row) > NAME_COL else None).lower()

    def has_class_header(row: List[Optional[Dict[str, Any]]]) -> bool:
        return any(_cell_text(x).lower() in ("class", "extra") for x in row[FIRST_LESSON_COL:])

    topic_row = _find_row(rows, lambda row: "теми" in c_text(row), 1)
    date_row = _find_row(rows, lambda row: "дати" in c_text(row), 2)
    header_row = _find_row(rows, has_class_header, -1)
    if header_row < 0:
        header_row = _find_row(rows, lambda row: "піб" in c_text(row), 4)

    header = rows[header_row] if header_row < len(rows) else []
    width = max((len(r) for r in rows), default=0)

    # Lesson columns: a "class" header, optionally followed by "extra"; anything else (month separators,
    # empty columns) is skipped, so the step between lessons is not assumed
    pending: List[Tuple[int, Optional[int], str, str, int]] = []
    c = FIRST_LESSON_COL
    while c < width:
        h = _cell_text(header[c] if c < len(header) else None).lower()
        if h == "class":
            extra = c + 1 if _cell_text(header[c + 1] if c + 1 < len(header) else None).lower() == "extra" else None
            label = merged_text(date_row, c) or merged_text(date_row + 1, c)
            topic_origin = merge_origin(topic_row, c)
            topic = _cell_text(cell(*topic_origin))
            pending.append((c, extra, label, topic, topic_origin[1]))
            c = (extra or c) + 1
            continue
        c += 1

    # Semester banners above the topics ("ОСІНЬ 2025", "ВЕСНА 2026") fix the year of the lessons after them
    banners: List[Tuple[int, Tuple[str, int]]] = []
    for r_i in range(0, max(topic_row, 1)):
        for c_i in range(FIRST_LESSON_COL, len(rows[r_i]) if r_i < len(rows) else 0):
            sem = semester_year(_cell_text(cell(r_i, c_i)))
            if sem:
                banners.append((c_i, sem))
    banners.sort()
    semesters: List[Optional[Tuple[str, int]]] = []
    seen_banner = -1
    for p in pending:
        current = max((b for b in banners if b[0] <= p[0]), default=None, key=lambda b: b[0])
        if current is not None and current[0] != seen_banner:
            semesters.append(current[1])
            seen_banner = current[0]
        else:
            semesters.append(None)
    # Header cells ("ПІБ учня", "class", "extra") are often merged over two rows, with "№" in the second
    # one: students start below the merged header, not right below the row that holds its text
    header_cols = {NAME_COL} | {p[0] for p in pending} | {p[1] for p in pending if p[1] is not None}
    header_bottom = header_row
    for m in merges:
        sr, er = int(m.get("startRowIndex", 0)), int(m.get("endRowIndex", 0))
        sc, ec = int(m.get("startColumnIndex", 0)), int(m.get("endColumnIndex", 0))
        if sr <= header_row < er and any(sc <= c < ec for c in header_cols):
            header_bottom = max(header_bottom, er - 1)
    # "№" / "ПІБ" on its own row right under the header (no merge) is still header
    while header_bottom + 1 < len(rows) and (
        "піб" in _cell_text(cell(header_bottom + 1, NAME_COL)).lower()
        or _cell_text(cell(header_bottom + 1, 0)) == "№"
    ):
        header_bottom += 1

    student_rows: List[int] = []
    r = header_bottom + 1
    while r < len(rows) and _cell_text(cell(r, NAME_COL)):
        student_rows.append(r)  # until the first empty name: reserve rows and "Учні 2025" notes are not students
        r += 1

    def filled(p: Tuple[int, Optional[int], str, str, int]) -> bool:
        for rr in student_rows:
            if is_green_background(_bg(cell(rr, p[0]))):
                return True
            # _grade_of: an unticked checkbox ("FALSE") is an empty cell
            if any(_grade_of(cell(rr, c)) != (None, "") for c in p[:2] if c is not None):
                return True
        return False

    dates = resolve_label_dates([p[2] for p in pending], today, semesters, [filled(p) for p in pending])
    lessons = [
        LessonColumn(
            class_col=p[0],
            extra_col=p[1],
            date_label=p[2],
            date_iso=d.isoformat() if d else None,
            topic=p[3],
            topic_col=p[4],
        )
        for p, d in zip(pending, dates, strict=True)
    ]

    green: Optional[Dict[str, float]] = None
    students: List[StudentRow] = []
    for r in student_rows:
        st = StudentRow(
            row_idx=r,
            number=_cell_text(cell(r, 0)),
            name=_cell_text(cell(r, NAME_COL)),
            total_score=_cell_text(cell(r, 1)),
        )
        for lc in lessons:
            cc = cell(r, lc.class_col)
            bg = _bg(cc)
            attended = is_green_background(bg)
            if attended and green is None and bg:
                green = bg
            cg, craw = _grade_of(cc)
            eg, eraw = _grade_of(cell(r, lc.extra_col)) if lc.extra_col is not None else (None, "")
            st.cells[lc.class_col] = StudentCell(
                attended=attended, class_grade=cg, class_raw=craw, extra_grade=eg, extra_raw=eraw
            )
        students.append(st)

    return ParsedTab(
        title=str(props.get("title") or ""),
        sheet_id=int(props.get("sheetId") or 0),
        topic_row=topic_row,
        date_row=date_row,
        header_row=header_row,
        first_student_row=header_bottom + 1,
        lessons=lessons,
        students=students,
        green=green or dict(DEFAULT_GREEN),
    )


def rgb_hex(c: Dict[str, float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c.get(k, 0.0) * 255))):02x}" for k in ("red", "green", "blue"))


def serialize_tab(tab: ParsedTab) -> Dict[str, Any]:
    return {
        "title": tab.title,
        "sheet_id": tab.sheet_id,
        "green_hex": rgb_hex(tab.green),
        "lessons": [
            {
                "class_col": lc.class_col,
                "extra_col": lc.extra_col,
                "date_label": lc.date_label,
                "date_iso": lc.date_iso,
                "topic": lc.topic,
            }
            for lc in tab.lessons
        ],
        "students": [
            {
                "row_idx": s.row_idx,
                "number": s.number,
                "name": s.name,
                "total_score": s.total_score,
                "average": round(s.average(), 2) if s.average() is not None else None,
                "cells": {
                    str(col): {
                        "attended": c.attended,
                        "class_grade": c.class_grade,
                        "class_raw": c.class_raw,
                        "extra_grade": c.extra_grade,
                        "extra_raw": c.extra_raw,
                    }
                    for col, c in s.cells.items()
                },
            }
            for s in tab.students
        ],
    }


# --- Writing ---------------------------------------------------------------------------------

_UNSET: Any = object()


@dataclass
class TopicUpdate:
    class_col: int
    date_label: str
    topic: str


@dataclass
class CellUpdate:
    row_idx: int
    class_col: int
    date_label: str
    student_name: str
    attended: Any = _UNSET  # bool
    class_grade: Any = _UNSET  # Optional[int]; None clears
    extra_grade: Any = _UNSET  # Optional[int]; None clears


def _valid_grade(g: Any) -> Optional[int]:
    if g is None:
        return None
    if isinstance(g, bool) or not isinstance(g, int) or not (MIN_GRADE <= g <= MAX_GRADE):
        raise GradebookError(f"Оцінка має бути цілим числом {MIN_GRADE}..{MAX_GRADE}")
    return g


def _update_cells(sheet_id: int, row: int, col: int, cell_data: Dict[str, Any], fields: str) -> Dict[str, Any]:
    return {
        "updateCells": {
            "start": {"sheetId": sheet_id, "rowIndex": row, "columnIndex": col},
            "rows": [{"values": [cell_data]}],
            "fields": fields,
        }
    }


def _value_request(sheet_id: int, row: int, col: int, grade: Optional[int]) -> Dict[str, Any]:
    data: Dict[str, Any] = {"userEnteredValue": {"numberValue": float(grade)}} if grade is not None else {}
    return _update_cells(sheet_id, row, col, data, "userEnteredValue")


def build_update_requests(
    tab: ParsedTab, topic_updates: Iterable[TopicUpdate], cell_updates: Iterable[CellUpdate]
) -> List[Dict[str, Any]]:
    """
    batchUpdate requests for the changes, checked against a FRESH parse of the tab: every target must
    still be the same lesson date / student name the teacher saw, and nothing is ever written to
    columns A-C or to the dates row.
    """
    reqs: List[Dict[str, Any]] = []
    sid = tab.sheet_id
    for tu in topic_updates:
        lc = tab.lesson_by_col(tu.class_col)
        if lc is None or lc.date_label != tu.date_label:
            raise GradebookError("Таблиця змінилась (колонка уроку не збігається) — оновіть журнал", 409)
        topic = (tu.topic or "").strip()
        if len(topic) > 500:
            raise GradebookError("Тема задовга")
        data: Dict[str, Any] = {"userEnteredValue": {"stringValue": topic}} if topic else {}
        reqs.append(_update_cells(sid, tab.topic_row, max(lc.topic_col, FIRST_LESSON_COL), data, "userEnteredValue"))

    for cu in cell_updates:
        lc = tab.lesson_by_col(cu.class_col)
        st = tab.student_by_row(cu.row_idx)
        if lc is None or lc.date_label != cu.date_label or st is None or st.name != cu.student_name.strip():
            raise GradebookError("Таблиця змінилась (учень або урок не збігається) — оновіть журнал", 409)
        if cu.row_idx < max(tab.first_student_row, tab.header_row + 1, tab.date_row + 1, tab.topic_row + 1):
            raise GradebookError("Заборонений рядок для запису")
        if cu.attended is not _UNSET:
            color = tab.green if cu.attended else WHITE
            reqs.append(
                _update_cells(
                    sid,
                    cu.row_idx,
                    lc.class_col,
                    {"userEnteredFormat": {"backgroundColor": dict(color)}},
                    "userEnteredFormat.backgroundColor",
                )
            )
        if cu.class_grade is not _UNSET:
            reqs.append(_value_request(sid, cu.row_idx, lc.class_col, _valid_grade(cu.class_grade)))
        if cu.extra_grade is not _UNSET:
            if lc.extra_col is None:
                raise GradebookError(f"У даті {lc.date_label} немає колонки extra")
            reqs.append(_value_request(sid, cu.row_idx, lc.extra_col, _valid_grade(cu.extra_grade)))

    for r in reqs:
        col = r["updateCells"]["start"]["columnIndex"]
        if col < FIRST_LESSON_COL:  # A "№", B "Загальний бал" (formula), C "ПІБ учня"
            raise GradebookError("Заборонена колонка для запису")
    return reqs


def apply_gradebook_updates(
    user: User,
    creds: Credentials,
    spreadsheet_id: str,
    tab_title: str,
    topic_updates: Sequence[TopicUpdate],
    cell_updates: Sequence[CellUpdate],
) -> int:
    """Writes the changes in one batchUpdate. Returns the number of requests sent."""
    fresh = get_parsed_tabs(user, creds, spreadsheet_id, [tab_title], refresh=True).get(tab_title)
    if fresh is None:
        raise GradebookError(f"Вкладку «{tab_title}» не знайдено в таблиці", 404)
    reqs = build_update_requests(fresh, topic_updates, cell_updates)
    if reqs:
        _sheets_call(creds, "POST", spreadsheet_id, ":batchUpdate", body={"requests": reqs})
    invalidate_cache(user.id, spreadsheet_id)
    return len(reqs)


# --- Tab <-> schedule slot matching ----------------------------------------------------------

_UA_DAYS = {
    "Monday": ("пн", "понеділок"),
    "Tuesday": ("вт", "вівторок"),
    "Wednesday": ("ср", "середа"),
    "Thursday": ("чт", "четвер"),
    "Friday": ("пт", "пʼятниця", "п'ятниця"),
    "Saturday": ("сб", "субота"),
    "Sunday": ("нд", "неділя"),
}
_TIME_RE = re.compile(r"(\d{1,2})[:.](\d{2})")


def _tokens(s: str) -> List[str]:
    s = re.sub(r"(?<=[a-zа-яіїєґ])(?=[A-ZА-ЯІЇЄҐ])", " ", s or "")  # "UnityPro" -> "Unity Pro"
    return [t for t in re.split(r"[^\wʼ']+", s.lower()) if t and not t.isdigit()]


def _name_similarity(course: str, tab: str) -> float:
    ct = [t for t in _tokens(course) if len(t) >= 2 and t not in {"о", "в"}]
    tt = _tokens(re.sub(_TIME_RE, " ", tab))
    if not ct or not tt:
        return 0.0
    hits = 0
    for t in ct:
        if any(x == t or (len(t) >= 3 and x.startswith(t)) or (len(x) >= 3 and t.startswith(x)) for x in tt):
            hits += 1
    overlap = hits / len(ct)
    compact_c = "".join(ct)
    compact_t = "".join(tt)
    ratio = difflib.SequenceMatcher(None, compact_c, compact_t).ratio()
    contains = 1.0 if compact_c and compact_c in compact_t else 0.0
    return max(overlap, ratio, contains * 0.95)


def score_tab_for_course(course_name: str, slots: Sequence[ScheduleSlot], tab_title: str) -> float:
    name = _name_similarity(course_name, tab_title)
    tab_low = tab_title.lower()
    tab_tokens = set(_tokens(tab_title))
    times = {f"{int(h):02d}:{m}" for h, m in _TIME_RE.findall(tab_title)}
    time_hit = any(s.start_time and s.start_time.strftime("%H:%M") in times for s in slots) if times else False
    day_hits = [any(a in tab_tokens or a in tab_low.split("+") for a in _UA_DAYS.get(s.day_of_week, ())) for s in slots]
    day_score = (sum(day_hits) / len(day_hits)) if day_hits else 0.0
    return round(0.6 * name + 0.25 * (1.0 if time_hit else 0.0) + 0.15 * day_score, 3)


def suggest_tabs_for_course(
    course_name: str, slots: Sequence[ScheduleSlot], tab_titles: Sequence[str]
) -> List[Tuple[str, float]]:
    scored = [(t, score_tab_for_course(course_name, slots, t)) for t in tab_titles if not is_service_tab(t)]
    scored.sort(key=lambda x: -x[1])
    return scored


def confident_tab(scored: Sequence[Tuple[str, float]]) -> Optional[str]:
    if not scored:
        return None
    best = scored[0]
    second = scored[1][1] if len(scored) > 1 else 0.0
    return best[0] if best[1] >= 0.7 and best[1] - second >= 0.1 else None


def course_slots(db: Session, user: User, course_name: str) -> List[ScheduleSlot]:
    return (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.user_id == user.id, ScheduleSlot.course_name == course_name)
        .order_by(ScheduleSlot.id)
        .all()
    )


def bound_tab(slots: Sequence[ScheduleSlot]) -> str:
    return next((s.gradebook_sheet_tab for s in slots if (s.gradebook_sheet_tab or "").strip()), "")


def bind_course_tab(db: Session, user: User, course_name: str, sheet_tab: str) -> int:
    """Saves the tab on EVERY slot of the course (a 'пн+ср' group has two slots). Returns slot count."""
    slots = course_slots(db, user, course_name)
    for s in slots:
        s.gradebook_sheet_tab = sheet_tab
    db.commit()
    return len(slots)


def course_bindings(db: Session, user: User) -> Dict[str, Dict[str, Any]]:
    """{course_name: {"sheet_tab", "lms_course_id", "slots": [...]}} over the teacher's schedule."""
    out: Dict[str, Dict[str, Any]] = {}
    for s in db.query(ScheduleSlot).filter(ScheduleSlot.user_id == user.id).order_by(ScheduleSlot.id).all():
        b = out.setdefault(s.course_name, {"sheet_tab": "", "lms_course_id": "", "slots": []})
        b["slots"].append(s)
        if not b["sheet_tab"] and (s.gradebook_sheet_tab or "").strip():
            b["sheet_tab"] = s.gradebook_sheet_tab
        if not b["lms_course_id"] and s.lms_course_id:
            b["lms_course_id"] = s.lms_course_id
    return out


def auto_bind_obvious_tabs(db: Session, user: User, tab_titles: Sequence[str]) -> Dict[str, str]:
    """Binds unbound courses whose best tab is a clear match. Returns {course_name: tab}."""
    done: Dict[str, str] = {}
    for course, b in course_bindings(db, user).items():
        if b["sheet_tab"] and b["sheet_tab"] in tab_titles:
            continue
        best = confident_tab(suggest_tabs_for_course(course, b["slots"], tab_titles))
        if best:
            for s in b["slots"]:
                s.gradebook_sheet_tab = best
            done[course] = best
    if done:
        db.commit()
    return done


# --- Debts (reminders) -----------------------------------------------------------------------

def _lesson_is_over(d: date, slots: Sequence[ScheduleSlot], now_school: datetime) -> bool:
    today = now_school.date()
    if d < today:
        return True
    if d > today:
        return False
    day_name = DAYS_ORDER[d.weekday()]
    todays = [s for s in slots if s.day_of_week == day_name and s.start_time]
    if not todays:
        return False
    tz = now_school.tzinfo
    for s in todays:
        start = datetime.combine(d, s.start_time if isinstance(s.start_time, time) else time(0), tzinfo=tz)
        if start + timedelta(minutes=int(s.duration_minutes or 50)) <= now_school:
            return True
    return False


def lesson_key(lc: LessonColumn) -> str:
    """Identifies a lesson date across years: "02.12" repeats in a tab that runs for more than a year."""
    return (lc.date_iso or lc.date_label)[:32]  # the column's length


def ignored_lessons(db: Session, user: User, sheet_tab: str) -> set[str]:
    """lesson_key() of the tab's lessons marked as not held."""
    rows = (
        db.query(GradebookIgnoredLesson)
        .filter(GradebookIgnoredLesson.user_id == user.id, GradebookIgnoredLesson.sheet_tab == sheet_tab)
        .all()
    )
    return {r.date_label for r in rows}


def lesson_debts(
    tab: ParsedTab,
    slots: Sequence[ScheduleSlot],
    ignored: set[str],
    now_school: Optional[datetime] = None,
    window_days: int = REMINDER_WINDOW_DAYS,
) -> List[Dict[str, Any]]:
    """Past lessons of the tab (last `window_days`) with something missing."""
    now_school = now_school or datetime.now(safe_zoneinfo(settings.SCHOOL_TIMEZONE))
    since = now_school.date() - timedelta(days=window_days)
    out: List[Dict[str, Any]] = []
    for lc in tab.lessons:
        if not lc.date_iso or lesson_key(lc) in ignored:
            continue
        d = date.fromisoformat(lc.date_iso)
        if d < since or not _lesson_is_over(d, slots, now_school):
            continue
        kinds: List[str] = []
        if not lc.topic.strip():
            kinds.append("missing_topic")
        cells = [s.cells.get(lc.class_col) or StudentCell() for s in tab.students]
        missing_grades = sum(1 for c in cells if c.attended and c.class_grade is None and not c.class_raw)
        if missing_grades:
            kinds.append("missing_grades")
        if tab.students and not any(c.attended or c.class_grade is not None or c.class_raw for c in cells):
            kinds.append("unmarked")
        if kinds:
            out.append(
                {
                    "sheet_tab": tab.title,
                    "class_col": lc.class_col,
                    "date_label": lc.date_label,
                    "date_iso": lc.date_iso,
                    "kinds": kinds,
                    "missing_grades": missing_grades,
                }
            )
    return out


def debt_message(item: Dict[str, Any]) -> str:
    parts = []
    if "unmarked" in item["kinds"]:
        parts.append("не відмічено присутність і оцінки")
    if "missing_grades" in item["kinds"]:
        parts.append(f"без оцінки: {item['missing_grades']}")
    if "missing_topic" in item["kinds"]:
        parts.append("немає теми")
    return ", ".join(parts)


EMPTY_REMINDERS: Dict[str, Any] = {"total_debts": 0, "by_course": {}, "items": []}


def _read_bound_tabs(
    user: User, creds: Credentials, wanted: Sequence[str], refresh: bool
) -> Tuple[Dict[str, ParsedTab], List[str]]:
    """
    (parsed tabs, titles that could not be read). Google rejects a whole request over one unknown tab, so
    a tab the teacher renamed or deleted must not hide the debts of the other courses.
    """
    sid = user.google_sheets_id
    wanted = list(dict.fromkeys(wanted))
    existing = {t["title"] for t in list_spreadsheet_tabs(user, creds, sid, refresh=refresh)["tabs"]}
    present = [t for t in wanted if t in existing]
    try:
        tabs = get_parsed_tabs(user, creds, sid, present, refresh)
    except Exception as exc:
        logger.warning("Reading the gradebook tabs of user %s together failed, trying one by one: %s", user.id, exc)
        tabs = {}
        for t in present:
            try:
                tabs.update(get_parsed_tabs(user, creds, sid, [t], refresh))
            except Exception as tab_exc:
                logger.warning("Gradebook tab %r of user %s is unreadable: %s", t, user.id, tab_exc)
        if present and not tabs:
            raise
    return tabs, [t for t in wanted if t not in tabs]


def compute_gradebook_reminders(db: Session, user: User, refresh: bool = False) -> Dict[str, Any]:
    if not gradebook_feature_enabled(user) or not (user.google_sheets_id or "").strip():
        return dict(EMPTY_REMINDERS)
    creds = get_valid_sheets_credentials(user)
    if creds is None:
        return {**EMPTY_REMINDERS, "error": "Google Sheets не підключено або доступ відкликано"}
    bindings = {c: b for c, b in course_bindings(db, user).items() if b["sheet_tab"]}
    if not bindings:
        return dict(EMPTY_REMINDERS)
    try:
        tabs, unread = _read_bound_tabs(user, creds, [b["sheet_tab"] for b in bindings.values()], refresh)
    except Exception as exc:
        logger.warning("Gradebook reminders for user %s failed: %s", user.id, exc)
        return {**EMPTY_REMINDERS, "error": "Не вдалося прочитати Google Таблицю"}
    items: List[Dict[str, Any]] = []
    by_course: Dict[str, int] = {}
    for course, b in bindings.items():
        tab = tabs.get(b["sheet_tab"])
        if tab is None:
            continue
        for d in lesson_debts(tab, b["slots"], ignored_lessons(db, user, tab.title)):
            items.append({**d, "course_name": course, "message": debt_message(d)})
            by_course[course] = by_course.get(course, 0) + 1
    items.sort(key=lambda x: (x["date_iso"] or "", x["course_name"]), reverse=True)
    out: Dict[str, Any] = {"total_debts": len(items), "by_course": by_course, "items": items}
    if unread:
        out["error"] = "Не вдалося прочитати вкладки: " + ", ".join(f"«{t}»" for t in unread)
    return out


# --- Autofill preview ------------------------------------------------------------------------

def typical_grade(student: StudentRow, default_grade: int = MAX_GRADE) -> int:
    avg = student.average()
    if avg is None:
        return default_grade
    return max(MIN_GRADE, min(MAX_GRADE, int(math.floor(avg + 0.5))))


def with_pending_edits(tab: ParsedTab, edits: Iterable[CellUpdate]) -> ParsedTab:
    """
    The tab as the teacher sees it: the sheet plus what they entered and have not saved yet. Otherwise a
    lesson they have just marked looks unmarked, and autofill would mark the absent students present.
    """
    out = copy.deepcopy(tab)  # the original is shared through the cache
    for e in edits:
        lc, st = out.lesson_by_col(e.class_col), out.student_by_row(e.row_idx)
        if lc is None or st is None or lc.date_label != e.date_label or st.name != e.student_name.strip():
            continue  # the sheet changed meanwhile: saving this edit will be refused anyway
        c = st.cells.setdefault(lc.class_col, StudentCell())
        if e.attended is not _UNSET:
            c.attended = bool(e.attended)
        if e.class_grade is not _UNSET:
            c.class_grade, c.class_raw = e.class_grade, ""
        if e.extra_grade is not _UNSET:
            c.extra_grade, c.extra_raw = e.extra_grade, ""
    return out


def build_autofill_preview(
    tab: ParsedTab,
    lesson_dates: Sequence[str],
    mark_all_present_if_unmarked: bool = False,
    fill_extra: bool = False,
    default_grade: int = MAX_GRADE,
    today: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """
    Proposed cell changes (nothing is written): a grade for every present student without one, from the
    student's average in this tab. `lesson_dates` are ISO dates or sheet labels; future lessons are skipped.
    """
    today = today or today_school()
    wanted = set(lesson_dates)
    proposals: List[Dict[str, Any]] = []
    for lc in tab.lessons:
        if lc.date_iso is None or not (lc.date_iso in wanted or lc.date_label in wanted):
            continue
        if date.fromisoformat(lc.date_iso) > today:
            continue
        cells = {s.row_idx: s.cells.get(lc.class_col) or StudentCell() for s in tab.students}
        unmarked = not any(c.attended or c.class_grade is not None or c.class_raw for c in cells.values())
        for s in tab.students:
            c = cells[s.row_idx]
            grade = typical_grade(s, default_grade)
            p: Dict[str, Any] = {}
            present = c.attended
            if not c.attended and unmarked and mark_all_present_if_unmarked:
                p["attended"] = True
                present = True
            if present and c.class_grade is None and not c.class_raw:
                p["class_grade"] = grade
            if fill_extra and present and lc.extra_col is not None and c.extra_grade is None and not c.extra_raw:
                p["extra_grade"] = grade
            if p:
                proposals.append(
                    {
                        "row_idx": s.row_idx,
                        "class_col": lc.class_col,
                        "student_name": s.name,
                        "date_label": lc.date_label,
                        "source": "autofill",
                        "comment": None,
                        **p,
                    }
                )
    return proposals


# --- Upload -> gradebook topic ---------------------------------------------------------------

def try_autosync_topic_to_gradebook(db: Session, user: User, rec: UploadRecord) -> bool:
    """
    After a video was linked in the LMS: write the lesson topic into the gradebook if that lesson's
    topic cell is still empty. Best effort: never raises, so a Sheets problem never breaks an upload.
    """
    try:
        if rec.lms_status != "synced" or not rec.lms_lesson_name:
            return False
        if not gradebook_feature_enabled(user) or not (user.google_sheets_id or "").strip():
            return False
        topic = extract_lesson_topic(rec.lms_lesson_name)
        tab_title = bound_tab(course_slots(db, user, rec.course_name))
        lesson_day = _upload_date(rec.lesson_date_str)
        if not topic or not tab_title or lesson_day is None:
            return False
        creds = get_valid_sheets_credentials(user)
        if creds is None:
            return False
        tab = get_parsed_tabs(user, creds, user.google_sheets_id, [tab_title], refresh=True).get(tab_title)
        if tab is None:
            return False
        lc = next((x for x in tab.lessons if x.date_iso == lesson_day.isoformat()), None)
        if lc is None or lc.topic.strip():
            return False
        apply_gradebook_updates(
            user, creds, user.google_sheets_id, tab_title, [TopicUpdate(lc.class_col, lc.date_label, topic)], []
        )
        return True
    except Exception:
        logger.exception("Gradebook topic autosync failed for upload %s", getattr(rec, "id", None))
        return False


def _upload_date(lesson_date_str: str) -> Optional[date]:
    s = (lesson_date_str or "").strip()[:10]
    try:
        return datetime.strptime(s, "%d.%m.%Y").date()
    except ValueError:
        return None
