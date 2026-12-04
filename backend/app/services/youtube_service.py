from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import Thumbnail, User
from app.services.thumbnail_service import get_thumbnail_file_path

YOUTUBE_SCOPES = ["https://www.googleapis.com/auth/youtube"]


def _shared_secret_path() -> Path:
    return settings.SHARED_DIR / "client_secret.json"


def _shared_token_path() -> Path:
    return settings.SHARED_DIR / "token.json"


def get_effective_client_secret_dict(user: User) -> Optional[Dict[str, Any]]:
    if user.youtube_client_secret_json:
        try:
            return json.loads(user.youtube_client_secret_json)
        except Exception:
            pass
    sp = _shared_secret_path()
    if sp.exists():
        try:
            return json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None


def get_valid_youtube_credentials(db: Session, user: User) -> Tuple[Optional[Credentials], str]:
    """
    Returns (Credentials, source) where source is 'personal' | 'shared' | 'none'.
    Automatically refreshes expired access_token if refresh_token is available.
    """
    token_json_str: Optional[str] = None
    source = "none"

    if user.youtube_token_json:
        token_json_str = user.youtube_token_json
        source = "personal"
    elif _shared_token_path().exists():
        token_json_str = _shared_token_path().read_text(encoding="utf-8")
        source = "shared"

    if not token_json_str:
        return None, "none"

    try:
        token_info = json.loads(token_json_str)
        # If token.json doesn't embed client_id/client_secret, enrich from client_secret.json
        if ("client_id" not in token_info or "client_secret" not in token_info):
            cs = get_effective_client_secret_dict(user)
            if cs:
                inner = cs.get("web") or cs.get("installed") or {}
                token_info.setdefault("client_id", inner.get("client_id"))
                token_info.setdefault("client_secret", inner.get("client_secret"))
                token_info.setdefault("token_uri", inner.get("token_uri", "https://oauth2.googleapis.com/token"))

        creds = Credentials.from_authorized_user_info(token_info, YOUTUBE_SCOPES)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                refreshed = creds.to_json()
                if source == "personal":
                    user.youtube_token_json = refreshed
                    db.commit()
                else:
                    _shared_token_path().write_text(refreshed, encoding="utf-8")
            else:
                return None, source
        return creds, source
    except Exception:
        return None, source


def inspect_youtube_status(db: Session, user: User) -> Dict[str, Any]:
    has_secret = get_effective_client_secret_dict(user) is not None
    creds, source = get_valid_youtube_credentials(db, user)
    if not creds:
        return {
            "connected": False,
            "source": source,
            "has_client_secret": has_secret,
            "channel_title": user.youtube_channel_title or None,
        }
    return {
        "connected": True,
        "source": source,
        "has_client_secret": has_secret,
        "channel_title": user.youtube_channel_title or ("Спільний канал школи" if source == "shared" else "Підключено"),
    }


def build_oauth_authorization_url(user: User, redirect_uri: str, state: str) -> str:
    cs = get_effective_client_secret_dict(user)
    if not cs:
        raise ValueError("Спочатку завантажте файл client_secret.json у Налаштуваннях YouTube")

    # Normalize 'installed' or 'web' client config for web redirect flow
    inner = cs.get("web") or cs.get("installed")
    if not inner:
        raise ValueError("Невірний формат client_secret.json (очікується ключ 'web' або 'installed')")

    client_config = {"web": {**inner, "redirect_uris": [redirect_uri]}}
    flow = Flow.from_client_config(client_config, scopes=YOUTUBE_SCOPES, state=state)
    flow.redirect_uri = redirect_uri
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    return auth_url


def exchange_oauth_code(db: Session, user: User, code: str, redirect_uri: str) -> str:
    cs = get_effective_client_secret_dict(user)
    if not cs:
        raise ValueError("Відсутній client_secret.json")

    inner = cs.get("web") or cs.get("installed")
    client_config = {"web": {**inner, "redirect_uris": [redirect_uri]}}
    flow = Flow.from_client_config(client_config, scopes=YOUTUBE_SCOPES)
    flow.redirect_uri = redirect_uri
    flow.fetch_token(code=code)
    creds = flow.credentials

    channel_title = fetch_channel_title(creds) or "YouTube Канал"
    user.youtube_token_json = creds.to_json()
    user.youtube_channel_title = channel_title
    db.commit()
    return channel_title


def fetch_channel_title(creds: Credentials) -> Optional[str]:
    try:
        yt = build("youtube", "v3", credentials=creds)
        res = yt.channels().list(part="snippet", mine=True).execute()
        items = res.get("items", [])
        if items:
            return items[0]["snippet"]["title"]
    except Exception:
        pass
    return None


def init_resumable_upload(
    creds: Credentials,
    title: str,
    description: str,
    file_size_bytes: int,
    mime_type: str = "video/mp4",
    origin: Optional[str] = None,
) -> str:
    """
    Initiates a YouTube Data API v3 Resumable Upload session and returns the unique upload URL.
    Passing `Origin` instructs Google's upload server to attach CORS headers so the teacher's browser
    can PUT chunks directly to YouTube without routing gigabytes through our backend!
    """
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
            "title": title[:100],  # YouTube API strictly enforces max 100 chars on video title
            "description": description,
            "categoryId": "27",  # Education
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
    """
    Fallback chunk forwarder used automatically when direct browser PUT hits a CORS block
    (e.g. Desktop OAuth client without Authorized JS Origins). Streams chunk straight to Google.
    Returns (http_status, completed_json_or_none, range_header_or_none).
    """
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


def apply_post_upload_actions(
    db: Session,
    user: User,
    creds: Credentials,
    video_id: str,
    course_name: str,
    thumbnail_id: Optional[int],
) -> Dict[str, str]:
    """
    After video bytes are on YouTube:
    1) Apply teacher's dynamic Thumbnail (if configured)
    2) Find or create unlisted Playlist named `course_name` and add video
    """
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
            pid = _find_playlist(yt, course_name) or _create_playlist(yt, course_name)
            yt.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": pid,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            notes.append("додано в плейлист")
        except Exception as exc:
            notes.append(f"помилка плейлиста: {exc}")

    return {"details": ", ".join(notes) if notes else "завантажено"}


def _find_playlist(yt: Any, title: str) -> Optional[str]:
    req = yt.playlists().list(part="snippet", mine=True, maxResults=50)
    while req:
        res = req.execute()
        for item in res.get("items", []):
            if item["snippet"]["title"] == title:
                return str(item["id"])
        req = yt.playlists().list_next(req, res)
    return None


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
