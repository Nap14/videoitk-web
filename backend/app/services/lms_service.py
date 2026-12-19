from __future__ import annotations

import base64
import json
import logging
import re
import time
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple, Union

import requests
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import SchoolSettings, UploadRecord, User

YELLOW_WARNING_SECONDS = 2 * 3600  # Warn yellow when <= 2 hours left on token

logger = logging.getLogger("videoitk.lms")

# SendPulse answers 409 when the lesson was changed at the same moment; the next try starts from its fresh content
CONFLICT_DELAYS_SEC = (2, 5)


def _refusal_reason(res: requests.Response) -> str:
    """SendPulse's own explanation of an error, one short line ('' if it gave none)."""
    try:
        data = res.json()
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    text = data.get("message") or data.get("error") or data.get("errors") or ""
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    return " ".join(text.split())[:200]


def get_school_settings(db: Session) -> SchoolSettings:
    row = db.query(SchoolSettings).filter(SchoolSettings.id == 1).first()
    if not row:
        row = SchoolSettings(id=1, lms_school_id=settings.DEFAULT_SCHOOL_ID)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def get_effective_school_id(db: Session, user: Optional[User] = None) -> str:
    ss = get_school_settings(db)
    if ss.lms_school_id:
        return ss.lms_school_id.strip()
    return settings.DEFAULT_SCHOOL_ID.strip()


def clean_lms_token(raw_token: str) -> str:
    token = (raw_token or "").strip().strip('"').strip("'")
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return token


def decode_jwt_payload_unverified(token: str) -> Optional[Dict[str, Any]]:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    payload_b64 = parts[1]
    padding = "=" * (-len(payload_b64) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload_b64 + padding).decode("utf-8")
        data = json.loads(decoded)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def format_duration_uk(seconds: int) -> str:
    if seconds <= 0:
        return "0 хв"
    hours = seconds // 3600
    mins = (seconds % 3600) // 60
    if hours >= 24:
        days = hours // 24
        rem_h = hours % 24
        return f"{days} дн {rem_h} год"
    if hours > 0:
        return f"{hours} год {mins} хв"
    return f"{mins} хв"


def inspect_lms_token(user: User, verify_online: bool = False, db: Optional[Session] = None) -> Dict[str, Any]:
    token = clean_lms_token(user.lms_token or "")
    school_id = get_effective_school_id(db, user) if db is not None else settings.DEFAULT_SCHOOL_ID.strip()

    if not token:
        return {
            "color": "red",
            "status": "missing",
            "label": "LMS: немає токена",
            "message": "Токен SendPulse ще не додано. Натисніть індикатор, щоб вставити токен.",
            "school_id": school_id,
            "expires_at": None,
            "seconds_remaining": None,
            "has_token": False,
        }

    now_ts = int(datetime.now(timezone.utc).timestamp())
    payload = decode_jwt_payload_unverified(token)
    exp_ts: Optional[int] = None
    expires_at_iso: Optional[str] = None
    seconds_remaining: Optional[int] = None

    if payload and isinstance(payload.get("exp"), (int, float)):
        exp_ts = int(payload["exp"])
        expires_at_iso = datetime.fromtimestamp(exp_ts, tz=timezone.utc).isoformat()
        seconds_remaining = exp_ts - now_ts

        if seconds_remaining <= 0:
            return {
                "color": "red",
                "status": "expired",
                "label": "LMS: токен стух",
                "message": "Термін дії токена SendPulse закінчився. Натисніть, щоб замінити його.",
                "school_id": school_id,
                "expires_at": expires_at_iso,
                "seconds_remaining": 0,
                "has_token": True,
            }

    # Optional live HTTP check against SendPulse Edu API
    online_ok: Optional[bool] = user.lms_last_api_ok
    online_error: str = user.lms_last_error or ""

    if verify_online:
        client = SendPulseLmsClient(token)
        ok, err_msg = client.ping_token(school_id)  # ok is None when SendPulse could not be reached
        online_ok = ok
        online_error = err_msg
        user.lms_last_api_ok = ok
        user.lms_last_checked_at = datetime.now(timezone.utc)
        user.lms_last_error = err_msg or ""

    if online_ok is False:
        return {
            "color": "red",
            "status": "invalid",
            "label": "LMS: помилка доступу",
            "message": online_error or "SendPulse відхилив токен (401/403). Натисніть, щоб оновити.",
            "school_id": school_id,
            "expires_at": expires_at_iso,
            "seconds_remaining": seconds_remaining,
            "has_token": True,
        }

    if online_ok is None and online_error:
        return {
            "color": "yellow",
            "status": "unknown",
            "label": "LMS: не вдалося перевірити",
            "message": online_error,
            "school_id": school_id,
            "expires_at": expires_at_iso,
            "seconds_remaining": seconds_remaining,
            "has_token": True,
        }

    if seconds_remaining is not None:
        left_str = format_duration_uk(seconds_remaining)
        if seconds_remaining <= YELLOW_WARNING_SECONDS:
            return {
                "color": "yellow",
                "status": "expiring_soon",
                "label": f"LMS: ще {left_str}",
                "message": f"Токен скоро закінчиться (залишилось {left_str}). Рекомендуємо оновити перед заливкою.",
                "school_id": school_id,
                "expires_at": expires_at_iso,
                "seconds_remaining": seconds_remaining,
                "has_token": True,
            }
        if not school_id:
            return {
                "color": "yellow",
                "status": "missing_school_id",
                "label": "LMS: вкажіть School ID",
                "message": f"Токен активний (ще {left_str}), але не вказано School ID школи в SendPulse.",
                "school_id": school_id,
                "expires_at": expires_at_iso,
                "seconds_remaining": seconds_remaining,
                "has_token": True,
            }
        return {
            "color": "green",
            "status": "active",
            "label": f"LMS: активний ({left_str})",
            "message": f"Токен живий, дійсний ще {left_str}.",
            "school_id": school_id,
            "expires_at": expires_at_iso,
            "seconds_remaining": seconds_remaining,
            "has_token": True,
        }

    # Non-JWT opaque token
    if online_ok is True and school_id:
        return {
            "color": "green",
            "status": "active",
            "label": "LMS: підключено",
            "message": "Токен перевірено, SendPulse відповідає успішно.",
            "school_id": school_id,
            "expires_at": None,
            "seconds_remaining": None,
            "has_token": True,
        }

    return {
        "color": "yellow",
        "status": "unverified",
        "label": "LMS: перевірте токен",
        "message": "Не вдалося визначити час дії токена автоматично — натисніть «Перевірити зв'язок».",
        "school_id": school_id,
        "expires_at": None,
        "seconds_remaining": None,
        "has_token": True,
    }


# --- SendPulse Lesson Content Models (1:1 compatible with desktop app) ---

class Link(BaseModel):
    model_config = ConfigDict(extra="allow")
    url: Optional[str] = None
    type: str = "link"
    selectedTariffs: List[Any] = Field(default_factory=list)


class ButtonBase(BaseModel):
    model_config = ConfigDict(extra="allow")
    color: List[str] = Field(default_factory=lambda: ["#ffffff"])
    background: List[str] = Field(default_factory=lambda: ["#2559aa"])
    borderColor: List[str] = Field(default_factory=lambda: ["rgba(255, 255, 255, 0)"])
    borderStyle: str = "solid"
    borderWidth: int = 2
    borderRadius: int = 8


class Button(BaseModel):
    model_config = ConfigDict(extra="allow")
    label: Optional[str] = None
    link: Optional[Link] = None
    size: str = "M"
    styleType: str = "custom"
    widthType: str = "full"
    buttonBase: Optional[ButtonBase] = None
    widthValue: int = 260
    isTargetBlank: bool = True


class Data(BaseModel):
    model_config = ConfigDict(extra="allow")
    button: Optional[Button] = None
    horizontalAlign: str = "L"
    horizontalIndent: str = "M"
    content: Optional[str] = None
    files: Optional[List[Any]] = None
    image: Optional[dict] = None


class Element(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: Optional[str] = ""
    name: Optional[str] = None
    label: Optional[str] = None
    data: Optional[Union[Data, dict, List[Any]]] = None


class Wrapper(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: Optional[str] = ""
    data: List[Any] = Field(default_factory=list)
    styles: Optional[dict] = Field(
        default_factory=lambda: {
            "background": "#ffffff",
            "paddingTop": "10px",
            "paddingLeft": "10px",
            "borderRadius": "0px",
            "paddingRight": "10px",
            "paddingBottom": "15px",
        }
    )
    element: Optional[Element] = None


class ContentObject(BaseModel):
    model_config = ConfigDict(extra="allow")
    content: List[Wrapper] = Field(default_factory=list)


def get_video_button_template(video_url: str, label: str = "Відео") -> dict:
    return {
        "id": str(uuid.uuid4()),
        "data": [],
        "styles": {
            "background": "#ffffff",
            "paddingTop": "10px",
            "paddingLeft": "10px",
            "borderRadius": "0px",
            "paddingRight": "10px",
            "paddingBottom": "15px",
        },
        "element": {
            "id": str(uuid.uuid4()),
            "data": {
                "button": {
                    "link": {"url": video_url, "type": "link", "selectedTariffs": []},
                    "size": "M",
                    "label": label,
                    "styleType": "custom",
                    "widthType": "full",
                    "buttonBase": {
                        "color": ["#373737"],
                        "background": ["#ffed4f"],
                        "borderColor": ["rgba(255, 255, 255, 0)"],
                        "borderStyle": "solid",
                        "borderWidth": 2,
                        "borderRadius": 8,
                    },
                    "widthValue": 260,
                    "description": None,
                    "isTargetBlank": True,
                },
                "horizontalAlign": "L",
                "horizontalIndent": "M",
            },
            "name": "button",
            "label": "widget_button_label",
        },
    }


class SendPulseContentService:
    def update_video(self, obj: dict, video_url: str) -> dict:
        parsed = ContentObject.model_validate(obj)
        existing_video_buttons: List[Button] = []
        empty_placeholder: Optional[Button] = None

        for wrapper in parsed.content:
            btn = self._get_button(wrapper)
            if not btn:
                continue

            curr_url = (btn.link.url or "").strip() if btn.link else ""
            if curr_url == video_url.strip():
                return parsed.model_dump(exclude_none=True)

            label = (btn.label or "").strip()
            if label.startswith("Відео") or ("youtu.be" in curr_url or "youtube.com" in curr_url):
                if not curr_url and not empty_placeholder:
                    empty_placeholder = btn
                else:
                    existing_video_buttons.append(btn)

        if empty_placeholder:
            if not empty_placeholder.link:
                empty_placeholder.link = Link()
            empty_placeholder.link.url = video_url
            idx = len(existing_video_buttons) + 1
            empty_placeholder.label = f"Відео {idx}"
        elif not existing_video_buttons:
            parsed.content.append(Wrapper.model_validate(get_video_button_template(video_url, label="Відео 1")))
        else:
            if existing_video_buttons[0].label == "Відео":
                existing_video_buttons[0].label = "Відео 1"
            new_label = f"Відео {len(existing_video_buttons) + 1}"
            parsed.content.append(Wrapper.model_validate(get_video_button_template(video_url, label=new_label)))

        return parsed.model_dump(exclude_none=True)

    def _get_button(self, wrapper: Wrapper) -> Optional[Button]:
        if not wrapper.element:
            return None
        if isinstance(wrapper.element.data, Data):
            return wrapper.element.data.button
        if isinstance(wrapper.element.data, dict) and "button" in wrapper.element.data:
            try:
                wrapper.element.data = Data.model_validate(wrapper.element.data)
                return wrapper.element.data.button
            except Exception:
                return None
        return None


class SendPulseLmsClient:
    BASE_URL = "https://login.sendpulse.com/api/edu-service/api/v1"

    def __init__(self, token: str):
        self.token = clean_lms_token(token)
        self.content_service = SendPulseContentService()
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Accept-Encoding": "identity",
        }

    def ping_token(self, school_id: str = "", sample_course_id: str = "") -> Tuple[Optional[bool], str]:
        """
        Verify that SendPulse accepts the Bearer token.
        Returns (True, "") if accepted, (False, msg) if rejected (401/403),
        (None, msg) if we could not tell (network error, 5xx, rate limit...).
        """
        if not self.token:
            return False, "Токен порожній"

        probe_url = (
            f"{self.BASE_URL}/courses/{school_id}/{sample_course_id}/lessons"
            if school_id and sample_course_id
            else f"{self.BASE_URL}/schools"
        )
        try:
            res = requests.get(probe_url, headers=self.headers, timeout=8)
        except requests.RequestException as exc:
            return None, f"Не вдалося з'єднатися з SendPulse: {exc.__class__.__name__}"

        if res.status_code in (401, 403):
            return False, f"SendPulse повернув {res.status_code} — токен недійсний або стух"
        if 200 <= res.status_code < 300:
            return True, ""
        if res.status_code == 404:
            # Auth is checked before routing: 404 means the token was accepted (path just doesn't exist)
            return True, ""
        return None, f"SendPulse тимчасово недоступний ({res.status_code}) — стан токена невідомий"

    def sync_video(
        self,
        school_id: str,
        course_id: str,
        lesson_date: datetime,
        video_url: str,
        lesson_id: Optional[int] = None,
    ) -> Tuple[str, Optional[str], str]:
        """
        Returns (status, lesson_name, details) where status is 'synced' | 'auth_error' | 'failed'.
        The lesson is found by the date in its name, or is the one the teacher picked (lesson_id).
        """
        if not self.token:
            return "auth_error", None, "Відсутній LMS токен"
        if not school_id:
            return "failed", None, "Не вказано LMS School ID"
        if not course_id:
            return "failed", None, "Не вказано LMS Course ID для цього курсу"

        d_str = lesson_date.strftime("%d.%m.%y")
        try:
            if lesson_id is not None:
                lesson = next((les for les in self.list_lessons(school_id, course_id) if les.get("id") == lesson_id), None)
                if not lesson:
                    return "failed", None, f"Обраний урок не знайдено в курсі {course_id}"
            else:
                lesson = self.get_lesson_by_name(school_id, course_id, lesson_date.date())
            if not lesson:
                return "failed", None, f"Урок з датою '{d_str}' не знайдено в курсі {course_id}"

            name = lesson.get("name", "N/A")
            lesson_id = lesson.get("id")
            url = f"{self.BASE_URL}/courses/{school_id}/{course_id}/lesson/{lesson_id}"
            for delay in (*CONFLICT_DELAYS_SEC, None):
                lesson_obj = self.get_lesson_content(school_id, course_id, lesson_id)
                if not lesson_obj:
                    return "failed", name, "Не вдалося завантажити вміст уроку"
                updated = self.content_service.update_video(lesson_obj, video_url)
                body = {
                    **lesson,
                    **lesson_obj,
                    "content": updated["content"],
                    "courseId": int(course_id),
                }
                res = requests.put(url, headers=self.headers, json=body, timeout=15)
                if res.status_code != 409 or delay is None:
                    break
                time.sleep(delay)
            if res.status_code in (401, 403):
                return "auth_error", name, "Токен LMS стух (401/403)"
            if res.status_code in (200, 204):
                return "synced", name, "Кнопку відео оновлено"
            reason = _refusal_reason(res)
            logger.warning(
                "SendPulse refused lesson %s of course %s: %s %s", lesson_id, course_id, res.status_code, reason
            )
            return "failed", name, f"Помилка API SendPulse ({res.status_code})" + (f": {reason}" if reason else "")
        except RuntimeError as exc:
            if "LMS_AUTH_ERROR" in str(exc):
                return "auth_error", None, "Токен LMS стух (401/403)"
            return "failed", None, str(exc)
        except Exception as exc:
            return "failed", None, str(exc)

    def get_lessons(self, sid: str, cid: str, content: bool = False) -> List[Any]:
        url = f"{self.BASE_URL}/courses/{sid}/{cid}/lessons"
        if content:
            url += "/content"
        res = requests.get(url, headers=self.headers, timeout=15)
        if res.status_code in (401, 403):
            raise RuntimeError("LMS_AUTH_ERROR")
        if res.status_code != 200:
            return []
        data = res.json()
        return data if isinstance(data, list) else data.get("data", [])

    def list_lessons(self, sid: str, cid: str) -> List[Dict[str, Any]]:
        """Every lesson of the course in its order, each with the name of its section in "section"."""
        out: List[Dict[str, Any]] = []
        for sec in self.get_lessons(sid, cid):
            if not isinstance(sec, dict):
                continue
            for les in sec.get("lessons", []) or []:
                if isinstance(les, dict) and les.get("id") is not None:
                    out.append({**les, "section": str(sec.get("name") or "")})
        return out

    def get_lesson_by_name(self, sid: str, cid: str, lesson_date: date) -> Optional[Dict[str, Any]]:
        """
        The lesson whose name carries the date with its year: "17.12.26", "17.12.2026", "17/12/26",
        "17-12-2026", "2026-12-17", "17 грудня 2026". "17.12" alone is not enough: a course can run longer
        than a year. The last such lesson wins.
        """
        found: Optional[Dict[str, Any]] = None
        for sec in self.get_lessons(sid, cid):
            if not isinstance(sec, dict):
                continue
            for les in sec.get("lessons", []):
                if isinstance(les, dict) and lesson_name_has_date(les.get("name") or "", lesson_date):
                    found = les
        return found

    def get_lesson_content(self, sid: str, cid: str, lid: Any) -> Optional[Dict[str, Any]]:
        for les in reversed(self.get_lessons(sid, cid, content=True)):
            if isinstance(les, dict) and les.get("id") == lid:
                return les
        return None

    def list_courses(self, school_id: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """
        Fetches all courses available to this teacher in SendPulse Edu LMS.
        Returns (courses_list, error_message) where each course is {"id": str, "name": str, "status": str}.
        """
        if not self.token:
            return [], "Відсутній LMS токен"
        sid = (school_id or "").strip()
        if not sid:
            return [], "Не вказано LMS School ID"

        candidate_urls = [
            f"{self.BASE_URL}/courses/{sid}",
            f"{self.BASE_URL}/schools/{sid}/courses",
            f"{self.BASE_URL}/courses?schoolId={sid}",
        ]

        last_err: Optional[str] = None
        for base_candidate in candidate_urls:
            try:
                courses, status_code = self._fetch_paginated_courses(base_candidate)
            except RuntimeError as exc:
                if "LMS_AUTH_ERROR" in str(exc):
                    return [], "Токен LMS стух або недійсний (401/403)"
                last_err = str(exc)
                continue
            except requests.RequestException as exc:
                return [], f"Помилка з'єднання з SendPulse: {exc.__class__.__name__}"

            if status_code == 404:
                continue
            if 200 <= status_code < 300:
                return courses, None
            last_err = f"SendPulse повернув код {status_code}"

        return [], last_err or "Не вдалося отримати список курсів із SendPulse LMS"

    def _fetch_paginated_courses(self, base_url: str) -> Tuple[List[Dict[str, Any]], int]:
        seen: Dict[str, Dict[str, Any]] = {}
        limit = 100
        last_status = 200

        for page_idx in range(10):  # up to 1000 courses safety cap
            offset = page_idx * limit
            sep = "&" if "?" in base_url else "?"
            paged_url = f"{base_url}{sep}limit={limit}&offset={offset}"
            res = requests.get(paged_url, headers=self.headers, timeout=12)
            last_status = res.status_code
            if res.status_code in (401, 403):
                raise RuntimeError("LMS_AUTH_ERROR")
            if res.status_code != 200:
                return [], res.status_code

            payload = res.json()
            raw_items, total = self._extract_course_items(payload)
            if not raw_items:
                break

            added_this_page = 0
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                cid = str(item.get("id") or item.get("courseId") or "").strip()
                cname = str(item.get("name") or item.get("title") or "").strip()
                if not cid or not cname:
                    continue
                if cid not in seen:
                    seen[cid] = {
                        "id": cid,
                        "name": cname,
                        "status": str(item.get("status") or ""),
                    }
                    added_this_page += 1

            # Stop if the endpoint doesn't paginate (returned everything at once or fewer than `limit`)
            if added_this_page == 0 or len(raw_items) < limit:
                break
            if total is not None and len(seen) >= total:
                break

        return list(seen.values()), last_status

    @staticmethod
    def _extract_course_items(payload: Any) -> Tuple[List[Any], Optional[int]]:
        if isinstance(payload, list):
            return payload, len(payload)
        if not isinstance(payload, dict):
            return [], None

        total: Optional[int] = None
        for t_key in ("total", "totalCount", "count"):
            if isinstance(payload.get(t_key), int):
                total = payload[t_key]
        if isinstance(payload.get("meta"), dict) and isinstance(payload["meta"].get("total"), int):
            total = payload["meta"]["total"]

        data = payload.get("data")
        if isinstance(data, list):
            return data, total
        if isinstance(data, dict):
            if isinstance(data.get("total"), int):
                total = data["total"]
            for sub in ("items", "courses", "list", "rows"):
                if isinstance(data.get(sub), list):
                    return data[sub], total
        for key in ("courses", "items", "list", "rows"):
            if isinstance(payload.get(key), list):
                return payload[key], total
        return [], total


# --- Lesson topics (gradebook) ----------------------------------------------------------------

# A full date anywhere ("30.11.26", "30.11.2026."), or a short "30.11" only at the very start: a short
# pattern anywhere would also eat version numbers like "Game Space 2.0".
_FULL_DATE_RE = re.compile(
    r"(?<![\d./-])(?:\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}\s+(?:січ|лют|берез|квіт|трав|черв|лип|серп|верес|жовт|листопад|груд)[а-яіїєґ]*\s+\d{4})(?![\d])\.?",
    re.IGNORECASE,
)
_LEADING_SHORT_DATE_RE = re.compile(r"^\s*\d{1,2}\.\d{1,2}(?![\d])\.?")
_EDGE_PUNCT = " \t.,:;-–—|/"


def extract_lesson_topic(raw_lesson_name: str) -> str:
    """
    "30.11.26 Бонус стрибка та невразливості" -> "Бонус стрибка та невразливості"
    "30.11.26. Робота зі скриптами" -> "Робота зі скриптами"
    "У10. 25.11.26 Двері та ключі" -> "У10. Двері та ключі"
    """
    s = (raw_lesson_name or "").strip()
    if not s:
        return ""
    cleaned, n = _FULL_DATE_RE.subn(" ", s, count=1)
    if not n:
        cleaned = _LEADING_SHORT_DATE_RE.sub(" ", s, count=1)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(_EDGE_PUNCT).strip()


_UK_MONTHS = ("січ", "лют", "берез", "квіт", "трав", "черв", "лип", "серп", "верес", "жовт", "листопад", "груд")
_NUM_DATE_RE = re.compile(r"(?<![\d.,/-])(\d{1,2})[./-](\d{1,2})(?:[./-](\d{4}|\d{2}))?(?![\d])(?![./-]\d)")
_ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_WORD_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})\s+([а-яіїєґ]+)(?:\s+(\d{4}))?", re.IGNORECASE)


def lesson_name_has_date(name: str, d: date) -> bool:
    """The name has this date together with its year (2 or 4 digits); a date without a year does not count."""
    dates = [(int(m.group(3)), int(m.group(2)), m.group(1)) for m in _ISO_DATE_RE.finditer(name)]
    dates += [(int(m.group(1)), int(m.group(2)), m.group(3)) for m in _NUM_DATE_RE.finditer(name)]
    for m in _WORD_DATE_RE.finditer(name):
        word = m.group(2).lower()
        month = next((i + 1 for i, stem in enumerate(_UK_MONTHS) if word.startswith(stem)), 0)
        if month:
            dates.append((int(m.group(1)), month, m.group(3)))
    return any(
        (day, month) == (d.day, d.month) and year is not None and int(year) in (d.year, d.year % 100)
        for day, month, year in dates
    )


def _topics_from_upload_records(
    db: Session, user: User, course_name: str, lms_course_id: str, wanted: List[date]
) -> Dict[str, str]:
    q = db.query(UploadRecord).filter(UploadRecord.user_id == user.id, UploadRecord.lms_lesson_name.isnot(None))
    if lms_course_id:
        q = q.filter((UploadRecord.lms_course_id == lms_course_id) | (UploadRecord.course_name == course_name))
    else:
        q = q.filter(UploadRecord.course_name == course_name)
    by_label = {d.strftime("%d.%m.%Y"): d for d in wanted}
    out: Dict[str, str] = {}
    for rec in q.order_by(UploadRecord.id.desc()).limit(500).all():
        d = by_label.get((rec.lesson_date_str or "").strip()[:10])
        if d is None or d.isoformat() in out:
            continue
        topic = extract_lesson_topic(rec.lms_lesson_name or "")
        if topic:
            out[d.isoformat()] = topic
    return out


def resolve_topics_for_dates(
    db: Session,
    user: User,
    course_name: str,
    lms_course_id: str,
    dates: List[date],
) -> Dict[str, str]:
    """
    Lesson topics for the given dates: {"2026-11-30": "Бонус стрибка та невразливості"}.
    One SendPulse request for the whole course; dates it misses (or every date, when the LMS token has
    expired) come from the lesson names already saved on this teacher's uploads.
    """
    wanted = sorted(set(dates))
    if not wanted:
        return {}
    out: Dict[str, str] = {}
    school_id = get_effective_school_id(db, user)
    token = user.lms_token
    if lms_course_id and school_id and token:
        try:
            sections = SendPulseLmsClient(token).get_lessons(school_id, lms_course_id)
            for sec in sections:
                if not isinstance(sec, dict):
                    continue
                for les in sec.get("lessons", []) or []:
                    name = str((les or {}).get("name") or "") if isinstance(les, dict) else ""
                    if not name:
                        continue
                    for d in wanted:
                        if d.isoformat() not in out and lesson_name_has_date(name, d):
                            topic = extract_lesson_topic(name)
                            if topic:
                                out[d.isoformat()] = topic
        except Exception as exc:  # expired token, network: fall back to saved lesson names
            logger.info("LMS topics for course %s unavailable: %s", lms_course_id, exc)

    missing = [d for d in wanted if d.isoformat() not in out]
    if missing:
        for k, v in _topics_from_upload_records(db, user, course_name, lms_course_id, missing).items():
            out.setdefault(k, v)
    return out
