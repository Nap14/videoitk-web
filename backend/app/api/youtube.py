from __future__ import annotations

import json
from typing import Any, Dict

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, is_admin, require_admin, require_superadmin
from app.models.entities import User
from app.services.youtube_service import (
    _shared_secret_path,
    _shared_token_path,
    build_oauth_authorization_url,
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
    shared: bool = Query(default=True),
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

    if shared:
        _shared_secret_path().write_text(json.dumps(parsed), encoding="utf-8")
    else:
        user.youtube_client_secret_json = json.dumps(parsed)
        db.commit()
    return inspect_youtube_status(db, user)


@router.post("/token-file")
async def upload_existing_token_file(
    file: UploadFile = File(...),
    shared: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Allows importing an existing token.json (personal or shared school channel) in 1 click."""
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
        _shared_token_path().write_text(json.dumps(parsed), encoding="utf-8")
    else:
        user.youtube_token_json = json.dumps(parsed)
        db.commit()

    creds, _ = get_valid_youtube_credentials(db, user)
    if creds:
        title = fetch_channel_title(creds)
        if title and not shared:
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
        auth_url = build_oauth_authorization_url(user, redirect_uri=redirect_uri, state=state)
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
    """Promotes the current user's YouTube credentials to the shared school channel."""
    if not user.youtube_token_json:
        raise HTTPException(status_code=400, detail="Спочатку підключіть або імпортуйте YouTube-токен")

    if user.youtube_client_secret_json:
        _shared_secret_path().write_text(user.youtube_client_secret_json, encoding="utf-8")
    _shared_token_path().write_text(user.youtube_token_json, encoding="utf-8")
    return inspect_youtube_status(db, user)


@router.delete("/disconnect")
def disconnect_youtube(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    user.youtube_token_json = None
    user.youtube_channel_title = None
    db.commit()
    return inspect_youtube_status(db, user)
