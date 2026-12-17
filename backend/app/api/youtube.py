from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.secret_store import (
    get_user_youtube_token,
    save_shared_youtube_token,
    save_user_youtube_token,
)
from app.core.security import (
    OAUTH_STATE_TTL_SECONDS,
    create_purpose_token,
    decode_purpose_token,
    get_current_user,
    is_admin,
    require_admin,
)
from app.models.entities import User
from app.services.google_oauth import MissingScopeError, pkce_state_fields, pkce_verifier_from_state
from app.services.lms_service import get_school_settings
from app.services.youtube_service import (
    build_oauth_authorization_url,
    disconnect_personal_youtube,
    exchange_oauth_code,
    fetch_channel_title,
    get_valid_youtube_credentials,
    inspect_youtube_status,
)

router = APIRouter(prefix="/api/youtube", tags=["youtube"])
logger = logging.getLogger("videoitk.youtube")

MAX_JSON_UPLOAD_BYTES = 256 * 1024


def safe_return_url(raw: Optional[str]) -> str:
    """
    Where to send the browser after Google OAuth. Only same-site relative paths ("/settings") or
    absolute URLs whose origin is one of our own frontends (CORS_ORIGINS / PUBLIC_BASE_URL) are allowed —
    anything else would make the callback an open redirect to a phishing site.
    """
    default = "/"
    if not raw:
        return default
    raw = raw.strip()
    if raw.startswith("/") and not raw.startswith("//") and "\\" not in raw:
        return raw
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return default
    origin = f"{parts.scheme}://{parts.netloc}".lower()
    allowed = {o.lower() for o in settings.CORS_ORIGINS}
    if settings.PUBLIC_BASE_URL:
        allowed.add(settings.PUBLIC_BASE_URL.lower())
    return raw if origin in allowed else default


def _redirect_uri(request: Request) -> str:
    base_url = settings.PUBLIC_BASE_URL or str(request.base_url).rstrip("/")
    return f"{base_url}/api/youtube/oauth/callback"


def _read_json_upload(file: UploadFile, label: str) -> Dict[str, Any]:
    raw = file.file.read(MAX_JSON_UPLOAD_BYTES + 1)
    if len(raw) > MAX_JSON_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"Файл {label} завеликий")
    try:
        parsed = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        raise HTTPException(status_code=400, detail=f"Файл {label} не є валідним JSON") from None
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail=f"Файл {label} має містити JSON-об'єкт")
    return parsed


@router.get("/status", summary="Is YouTube connected")
def youtube_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return inspect_youtube_status(db, user)


@router.post(
    "/token-file",
    summary="Import an existing token.json",
    description=(
        "Stored encrypted in a file, not in the database. `shared=true` (the school's channel) is for "
        "admins only."
    ),
)
def upload_existing_token_file(
    file: UploadFile = File(...),
    shared: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Allows importing an existing token.json into encrypted secret storage (never in SQL DB)."""
    if shared and not is_admin(user):
        raise HTTPException(status_code=403, detail="Лише адміністратор може оновлювати спільний канал школи")

    parsed = _read_json_upload(file, "token.json")

    if "refresh_token" not in parsed and "token" not in parsed:
        raise HTTPException(status_code=400, detail="Файл не схожий на OAuth token.json")

    if shared:
        save_shared_youtube_token(parsed)
    else:
        save_user_youtube_token(user.id, parsed)

    creds, src = get_valid_youtube_credentials(db, user)
    if creds:
        title = fetch_channel_title(creds)
        if title:
            if src == "shared" or shared:
                ss = get_school_settings(db)
                ss.shared_youtube_channel_title = title
            else:
                user.youtube_channel_title = title
            db.commit()

    return inspect_youtube_status(db, user)


@router.get(
    "/oauth/start",
    summary="Start connecting YouTube",
    description="Returns `auth_url`: open it in a browser within 10 minutes.",
)
def start_youtube_oauth(
    request: Request,
    frontend_return_url: str = Query(default="/settings"),
    user: User = Depends(get_current_user),
) -> Dict[str, str]:
    redirect_uri = _redirect_uri(request)
    # `state` is a signed, 10-minute token telling the callback WHICH teacher started the login
    # and where to return. It cannot be forged or reused later.
    verifier, pkce = pkce_state_fields()
    state = create_purpose_token(
        "oauth_state",
        {"uid": user.id, "ret": safe_return_url(frontend_return_url), **pkce},
        OAUTH_STATE_TTL_SECONDS,
    )
    try:
        auth_url = build_oauth_authorization_url(redirect_uri=redirect_uri, state=state, code_verifier=verifier)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"auth_url": auth_url, "redirect_uri": redirect_uri}


@router.get(
    "/oauth/callback",
    summary="Return from Google (YouTube)",
    description="Called by Google, not by a person. Protected by a signed `state`.",
)
def youtube_oauth_callback(
    request: Request,
    state: str = Query(...),
    code: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    payload = decode_purpose_token(state, "oauth_state")
    if not payload:
        raise HTTPException(status_code=400, detail="Посилання авторизації недійсне або прострочене. Спробуйте ще раз.")
    try:
        uid = int(payload["uid"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Недійсний параметр state") from None
    ret = safe_return_url(str(payload.get("ret") or "/"))
    sep = "&" if "?" in ret else "?"

    if error or not code:  # e.g. the teacher pressed "Cancel" on Google's consent screen
        logger.warning("YouTube OAuth: Google returned error=%r (no code: %s)", error, not code)
        return RedirectResponse(url=f"{ret}{sep}youtube=error")

    user = db.query(User).filter(User.id == uid).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")

    try:
        exchange_oauth_code(
            db, user, code=code, redirect_uri=_redirect_uri(request), code_verifier=pkce_verifier_from_state(payload)
        )
    except MissingScopeError:
        logger.warning("YouTube OAuth: user %s did not grant the YouTube scope", user.id)
        return RedirectResponse(url=f"{ret}{sep}youtube=scope")
    except Exception:
        logger.exception("Google OAuth code exchange failed")
        return RedirectResponse(url=f"{ret}{sep}youtube=error")

    return RedirectResponse(url=f"{ret}{sep}youtube=connected")


@router.post("/share-current", summary="Share my channel with the school")
def share_current_youtube_to_school(
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Promotes the current admin's YouTube token to the encrypted shared school channel."""
    personal_tok = get_user_youtube_token(user.id)
    if not personal_tok:
        raise HTTPException(status_code=400, detail="Спочатку підключіть або імпортуйте YouTube-токен")

    save_shared_youtube_token(personal_tok)
    if user.youtube_channel_title:
        ss = get_school_settings(db)
        ss.shared_youtube_channel_title = user.youtube_channel_title
        db.commit()
    return inspect_youtube_status(db, user)


@router.delete("/disconnect", summary="Disconnect my YouTube")
def disconnect_youtube(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    disconnect_personal_youtube(db, user)
    return inspect_youtube_status(db, user)
