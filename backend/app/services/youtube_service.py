from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.secret_store import (
    delete_user_youtube_token,
    get_google_client_secret,
    get_shared_youtube_token,
    get_user_youtube_token,
    save_shared_youtube_token,
    save_user_youtube_token,
)
from app.models.entities import Thumbnail, User
from app.services.google_oauth import fetch_credentials
from app.services.lms_service import get_school_settings
from app.services.thumbnail_service import get_thumbnail_file_path

YOUTUBE_SCOPES = ["https://www.googleapis.com/auth/youtube"]


def get_effective_client_secret_dict() -> Optional[Dict[str, Any]]:
    return get_google_client_secret()


def get_valid_youtube_credentials(db: Session, user: User) -> Tuple[Optional[Credentials], str]:
    """
    Returns (Credentials, source) where source is 'personal' | 'shared' | 'none'.
    Reads encrypted token from secret_store (never stored in SQL tables).
    """
    token_info = get_user_youtube_token(user.id)
    source = "personal" if token_info else "none"

    if not token_info:
        token_info = get_shared_youtube_token()
        if token_info:
            source = "shared"

    if not token_info:
        return None, "none"

    try:
        token_copy = dict(token_info)
        if "client_id" not in token_copy or "client_secret" not in token_copy:
            cs = get_effective_client_secret_dict()
            if cs:
                inner = cs.get("web") or cs.get("installed") or {}
                token_copy.setdefault("client_id", inner.get("client_id"))
                token_copy.setdefault("client_secret", inner.get("client_secret"))
                token_copy.setdefault("token_uri", inner.get("token_uri", "https://oauth2.googleapis.com/token"))

        creds = Credentials.from_authorized_user_info(token_copy, YOUTUBE_SCOPES)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                refreshed_dict = json.loads(creds.to_json())
                if source == "personal":
                    save_user_youtube_token(user.id, refreshed_dict)
                else:
                    save_shared_youtube_token(refreshed_dict)
            else:
                return None, source
        return creds, source
    except Exception:
        return None, source


def inspect_youtube_status(db: Session, user: User) -> Dict[str, Any]:
    has_secret = get_effective_client_secret_dict() is not None
    creds, source = get_valid_youtube_credentials(db, user)
    if not creds:
        return {
            "connected": False,
            "source": source,
            "has_client_secret": has_secret,
            "channel_title": None,
        }

    ss = get_school_settings(db)
    if source == "personal":
        ch_title = user.youtube_channel_title or "Особистий канал"
    else:
        ch_title = ss.shared_youtube_channel_title or "Спільний канал школи"

    return {
        "connected": True,
        "source": source,
        "has_client_secret": has_secret,
        "channel_title": ch_title,
    }


def build_oauth_authorization_url(redirect_uri: str, state: str, code_verifier: str) -> str:
    cs = get_effective_client_secret_dict()
    if not cs:
        raise ValueError("Google OAuth не налаштовано на сервері")

    inner = cs.get("web") or cs.get("installed")
    if not inner:
        raise ValueError("Невірний формат client_secret (очікується ключ 'web' або 'installed')")

    client_config = {"web": {**inner, "redirect_uris": [redirect_uri]}}
    flow = Flow.from_client_config(client_config, scopes=YOUTUBE_SCOPES, state=state, code_verifier=code_verifier)
    flow.redirect_uri = redirect_uri
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        prompt="consent",
    )
    return auth_url


def exchange_oauth_code(db: Session, user: User, code: str, redirect_uri: str, code_verifier: str) -> str:
    cs = get_effective_client_secret_dict()
    if not cs:
        raise ValueError("Google OAuth не налаштовано на сервері")

    inner = cs.get("web") or cs.get("installed")
    client_config = {"web": {**inner, "redirect_uris": [redirect_uri]}}
    flow = Flow.from_client_config(client_config, scopes=YOUTUBE_SCOPES, code_verifier=code_verifier)
    flow.redirect_uri = redirect_uri
    creds = fetch_credentials(flow, code, YOUTUBE_SCOPES)

    channel_title = fetch_channel_title(creds) or "YouTube Канал"
    save_user_youtube_token(user.id, json.loads(creds.to_json()))
    user.youtube_channel_title = channel_title
    db.commit()
    return channel_title


def disconnect_personal_youtube(db: Session, user: User) -> None:
    delete_user_youtube_token(user.id)
    user.youtube_channel_title = None
    db.commit()


def fetch_channel_title(creds: Credentials) -> Optional[str]:
    try:
        yt = build("youtube", "v3", credentials=creds)
        res = yt.channels().list(part="snippet", mine=True).execute()
        items = res.get("items", [])
        if items:
            return items[0]["snippet"]["title"]
    except Exception as exc:
        logger.warning("Could not fetch YouTube channel title: %s", exc)
    return None


def init_resumable_upload(
    creds: Credentials,
    title: str,
    description: str,
    file_size_bytes: int,
    mime_type: str = "video/mp4",
    origin: Optional[str] = None,
) -> str:
    url = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
    headers: Dict[str, str] = {
        "Authorization": f"Bearer {creds.token}",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(file_size_bytes),
        "X-Upload-Content-Type": mime_type or "video/mp4",
    }
    if origin:
        headers["Origin"] = origin

    body = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": "unlisted",
            "selfDeclaredMadeForKids": False,
        },
    }

    res = requests.post(url, headers=headers, json=body, timeout=20)
    if res.status_code not in (200, 201) or "Location" not in res.headers:
        raise RuntimeError(f"YouTube не створив сесію завантаження ({res.status_code}): {res.text[:300]}")

    return res.headers["Location"]


def proxy_chunk_to_youtube(
    resumable_url: str,
    chunk_bytes: bytes,
    content_range: str,
    content_type: str = "video/mp4",
) -> Tuple[int, Optional[Dict[str, Any]], Optional[str]]:
    headers = {
        "Content-Length": str(len(chunk_bytes)),
        "Content-Range": content_range,
        "Content-Type": content_type,
    }
    res = requests.put(resumable_url, headers=headers, data=chunk_bytes, timeout=120)
    if res.status_code in (200, 201):
        return res.status_code, res.json(), None
    if res.status_code == 308:
        return 308, None, res.headers.get("Range")
    raise RuntimeError(f"Помилка передачі чанку в YouTube ({res.status_code}): {res.text[:300]}")


logger = logging.getLogger("videoitk.youtube")

# YouTube sometimes answers a playlist insert with 409 "The operation was aborted" (reason
# SERVICE_UNAVAILABLE), or a 5xx/429, and accepts the same call seconds later. These are retried;
# anything else (no access, playlist not found, quota) fails at once.
RETRY_DELAYS_SEC: Sequence[float] = (2, 5, 10)
_TRANSIENT_REASONS = {"SERVICE_UNAVAILABLE", "backendError", "internalError", "rateLimitExceeded"}


def is_transient_youtube_error(exc: Exception) -> bool:
    if not isinstance(exc, HttpError):
        return False
    status = int(getattr(exc.resp, "status", 0) or 0)
    if status >= 500 or status == 429:
        return True
    reasons = {str(d.get("reason", "")) for d in (exc.error_details or []) if isinstance(d, dict)}
    if not reasons:  # older client versions: look at the raw body
        body = exc.content.decode("utf-8", "ignore") if isinstance(exc.content, bytes) else str(exc.content)
        reasons = {r for r in _TRANSIENT_REASONS if r in body}
    if status == 409:  # 409 is usually a real conflict; only "aborted / service unavailable" is temporary
        return bool(reasons & _TRANSIENT_REASONS)
    return bool(reasons & {"backendError", "internalError"})


def execute_with_retry(
    request: Any,
    delays: Sequence[float] = RETRY_DELAYS_SEC,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """request.execute(), repeated after each delay while YouTube reports a temporary failure."""
    for attempt in range(len(delays) + 1):
        try:
            return request.execute()
        except HttpError as exc:
            if attempt >= len(delays) or not is_transient_youtube_error(exc):
                raise
            logger.info("YouTube temporary error (%s), retry %d in %ss", exc.resp.status, attempt + 1, delays[attempt])
            sleep(delays[attempt])
    raise AssertionError("unreachable")


def apply_post_upload_actions(
    db: Session,
    user: User,
    creds: Credentials,
    video_id: str,
    course_name: str,
    thumbnail_id: Optional[int],
) -> Dict[str, str]:
    yt = build("youtube", "v3", credentials=creds)
    notes = []

    if thumbnail_id:
        thumb = (
            db.query(Thumbnail)
            .filter(
                Thumbnail.id == thumbnail_id,
                or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)),
            )
            .first()
        )
        if thumb:
            t_path = get_thumbnail_file_path(thumb.user_id, thumb)
            if t_path.exists():
                try:
                    yt.thumbnails().set(
                        videoId=video_id,
                        media_body=MediaFileUpload(str(t_path), mimetype=thumb.mime_type),
                    ).execute()
                    notes.append("обкладинку встановлено")
                except Exception as exc:
                    notes.append(f"помилка обкладинки: {exc}")

    if course_name:
        try:
            add_to_course_playlist(yt, course_name, video_id)
            notes.append("додано в плейлист")
        except Exception as exc:
            notes.append(f"помилка плейлиста: {exc}")

    return {"details": ", ".join(notes) if notes else "завантажено"}


# "…/2 частина", "… 1-а частина", "… частина 2", "… Ч2", "… part 2" at the end of a course name: a part of one lesson
_PART_RE = re.compile(
    r"(?:^|[\s/\-_,]+)(?:(\d{1,2})\s*-?\s*(?:[аa]\s+)?частин[аи]|частин[аи]\s*(\d{1,2})|ч\.?\s*(\d{1,2})|part\s*(\d{1,2}))[\s/.]*$",
    re.IGNORECASE,
)


def split_course_part(course_name: str, part_suffix: str = "") -> Tuple[str, str]:
    """
    Teachers sometimes write the part into the course name ("Курс/2 частина"): it then gets its own playlist.
    Returns the course without it and the part as the usual " Ч2" suffix (a suffix given already wins).
    """
    m = _PART_RE.search(course_name or "")
    if not m or m.start() == 0:
        return course_name, part_suffix
    num = next(g for g in m.groups() if g)
    return course_name[: m.start()].rstrip(" /-_,"), part_suffix or f" Ч{int(num)}"


def _title_words(title: str) -> List[str]:
    low = (title or "").lower().replace("’", "'")
    return re.findall(r"[a-zа-яіїєґ']+|\d+(?:\.\d+)?", low)


def _playlist_key(title: str) -> str:
    """Spaces around "/", a trailing "/" and letter case do not make another playlist."""
    return " ".join(re.sub(r"\s*/\s*", "/", split_course_part(title)[0].lower()).split()).strip(" /")


MAX_EXTRA_PLAYLIST_WORDS = 2


def pick_course_playlist(playlists: List[Dict[str, Any]], course_name: str) -> Optional[str]:
    """
    The teacher's playlist for a course: the same title; else the same title written a bit differently
    ("Курс/ Група/Шевченко/"); else the only playlist that has all words of the course and at most two more
    ("Шевченко" -> "Шевченко Анна"). Ties go to the playlist with more videos. None: create a new one.
    """
    for same in (
        lambda p: p["snippet"]["title"] == course_name,
        lambda p: _playlist_key(p["snippet"]["title"]) == _playlist_key(course_name),
    ):
        found = [p for p in playlists if same(p)]
        if found:
            return str(max(found, key=_video_count)["id"])

    words = set(_title_words(split_course_part(course_name)[0]))
    if len(words) < 2:
        return None
    best: List[Tuple[int, Dict[str, Any]]] = []
    for p in playlists:
        title_words = set(_title_words(split_course_part(p["snippet"]["title"])[0]))
        extra = len(title_words - words)
        if words <= title_words and extra <= MAX_EXTRA_PLAYLIST_WORDS:
            best.append((extra, p))
    if not best:
        return None
    fewest = min(e for e, _ in best)
    found = [p for e, p in best if e == fewest]
    return str(max(found, key=_video_count)["id"])


def _video_count(p: Dict[str, Any]) -> int:
    return int((p.get("contentDetails") or {}).get("itemCount") or 0)


def _list_playlists(yt: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    req = yt.playlists().list(part="snippet,contentDetails", mine=True, maxResults=50)
    while req:
        res = req.execute()
        out += res.get("items", [])
        req = yt.playlists().list_next(req, res)
    return out


# A playlist made a second ago is not ready yet: YouTube answers the insert with 409 "alreadyExists"
FRESH_PLAYLIST_DELAYS_SEC: Sequence[float] = (3, 8, 15)


def _is_already_exists(exc: Exception) -> bool:
    if not isinstance(exc, HttpError) or int(getattr(exc.resp, "status", 0) or 0) != 409:
        return False
    return any(isinstance(d, dict) and d.get("reason") == "alreadyExists" for d in (exc.error_details or []))


def add_to_course_playlist(
    yt: Any,
    course_name: str,
    video_id: str,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Puts the video into the course playlist (found or made); returns the playlist id."""
    pid = pick_course_playlist(_list_playlists(yt), course_name)
    fresh = pid is None
    if pid is None:
        pid = _create_playlist(yt, split_course_part(course_name)[0])
    body = {"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
    delays = FRESH_PLAYLIST_DELAYS_SEC if fresh else ()
    for attempt in range(len(delays) + 1):
        try:
            execute_with_retry(yt.playlistItems().insert(part="snippet", body=body), sleep=sleep)
            return pid
        except HttpError as exc:
            if attempt >= len(delays) or not _is_already_exists(exc):
                raise
            sleep(delays[attempt])
    raise AssertionError("unreachable")


def _create_playlist(yt: Any, title: str) -> str:
    res = (
        yt.playlists()
        .insert(
            part="snippet,status",
            body={
                "snippet": {"title": title[:150], "description": f"Записи курсу {title}"},
                "status": {"privacyStatus": "unlisted"},
            },
        )
        .execute()
    )
    return str(res["id"])
