from __future__ import annotations

import json
from typing import Any, Dict

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.secret_store import (
    get_user_youtube_token,
    save_google_client_secret,
    save_shared_youtube_token,
    save_user_youtube_token,
)
from app.core.security import get_current_user, is_admin, require_admin, require_superadmin
from app.models.entities import User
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


@router.get("/status")
def youtube_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return inspect_youtube_status(db, user)


@router.post("/client-secret")
async def upload_client_secret(
    file: UploadFile = File(...),
    user: User = Depends(require_superadmin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    raw_str = (await file.read()).decode("utf-8", errors="replace")
    try:
        parsed = json.loads(raw_str)
    except Exception:
        raise HTTPException(status_code=400, detail="Файл не є валідним JSON")

    if "web" not in parsed and "installed" not in parsed:
        raise HTTPException(
            status_code=400,
            detail="Невірний формат client_secret.json (відсутній об'єкт 'web' або 'installed')",
        )

    save_google_client_secret(parsed)
    return inspect_youtube_status(db, user)


@router.post("/token-file")
async def upload_existing_token_file(
    file: UploadFile = File(...),
    shared: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Allows importing an existing token.json into encrypted secret storage (never in SQL DB)."""
    if shared and not is_admin(user):
        raise HTTPException(status_code=403, detail="Лише адміністратор може оновлювати спільний канал школи")

    raw_str = (await file.read()).decode("utf-8", errors="replace")
    try:
        parsed = json.loads(raw_str)
    except Exception:
        raise HTTPException(status_code=400, detail="Файл token.json не є валідним JSON")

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


@router.get("/oauth/start")
def start_youtube_oauth(
    request: Request,
    frontend_return_url: str = Query(default="/settings"),
    user: User = Depends(get_current_user),
) -> Dict[str, str]:
    base_url = str(request.base_url).rstrip("/")
    redirect_uri = f"{base_url}/api/youtube/oauth/callback"
    state = jwt.encode(
        {"uid": user.id, "ret": frontend_return_url},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    try:
        auth_url = build_oauth_authorization_url(redirect_uri=redirect_uri, state=state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"auth_url": auth_url, "redirect_uri": redirect_uri}


@router.get("/oauth/callback")
def youtube_oauth_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    try:
        payload = jwt.decode(state, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        uid = int(payload["uid"])
        ret = str(payload.get("ret") or "/settings")
    except Exception:
        raise HTTPException(status_code=400, detail="Недійсний параметр state")

    user = db.query(User).filter(User.id == uid).first()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")

    base_url = str(request.base_url).rstrip("/")
    redirect_uri = f"{base_url}/api/youtube/oauth/callback"
    exchange_oauth_code(db, user, code=code, redirect_uri=redirect_uri)

    sep = "&" if "?" in ret else "?"
    return RedirectResponse(url=f"{ret}{sep}youtube=connected")


@router.post("/share-current")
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


@router.delete("/disconnect")
def disconnect_youtube(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    disconnect_personal_youtube(db, user)
    return inspect_youtube_status(db, user)
