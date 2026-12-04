from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    is_admin,
    is_superadmin,
    verify_password,
)
from app.models.entities import User
from app.services.lms_service import (
    clean_lms_token,
    get_effective_school_id,
    get_school_settings,
    inspect_lms_token,
)
from app.services.schedule_matcher import safe_zoneinfo
from app.services.youtube_service import inspect_youtube_status

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    name: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    timezone: str = Field(default="Europe/Kyiv", max_length=64)


class LoginRequest(BaseModel):
    email: str
    password: str


class UpdateProfileRequest(BaseModel):
    name: Optional[str] = None
    timezone: Optional[str] = None
    lms_school_id: Optional[str] = None
    lms_token: Optional[str] = None


def serialize_user(db: Session, user: User) -> Dict[str, Any]:
    effective_school_id = get_effective_school_id(db, user)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "is_admin": is_admin(user),
        "is_superadmin": is_superadmin(user),
        "timezone": user.timezone,
        "lms_school_id": effective_school_id,
        "lms_health": inspect_lms_token(user, verify_online=False, db=db),
        "youtube": inspect_youtube_status(db, user),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    norm_email = req.email.strip().lower()
    if "@" not in norm_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Введіть коректну email-адресу")

    existing = db.query(User).filter(User.email == norm_email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Викладач із такою поштою вже зареєстрований")

    tz_obj = safe_zoneinfo(req.timezone, settings.DEFAULT_TIMEZONE)
    tz_key = getattr(tz_obj, "key", settings.DEFAULT_TIMEZONE)

    user = User(
        email=norm_email,
        name=req.name.strip(),
        password_hash=hash_password(req.password),
        role="teacher",
        timezone=tz_key,
        lms_school_id=settings.DEFAULT_SCHOOL_ID,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.email, user.role)
    return {"access_token": token, "user": serialize_user(db, user)}


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    norm_email = req.email.strip().lower()
    user = db.query(User).filter(User.email == norm_email).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Невірна пошта або пароль")

    token = create_access_token(user.id, user.email, user.role)
    return {"access_token": token, "user": serialize_user(db, user)}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"user": serialize_user(db, user)}


@router.patch("/profile")
def update_profile(
    req: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if req.name is not None and req.name.strip():
        user.name = req.name.strip()
    if req.timezone is not None and req.timezone.strip():
        tz_obj = safe_zoneinfo(req.timezone.strip(), user.timezone)
        user.timezone = getattr(tz_obj, "key", user.timezone)
    if req.lms_school_id is not None:
        new_sid = req.lms_school_id.strip()
        if new_sid != get_effective_school_id(db, user):
            if not is_admin(user):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Змінювати LMS School ID школи може лише адміністратор",
                )
            ss = get_school_settings(db)
            ss.lms_school_id = new_sid
            ss.updated_by_user_id = user.id
    if req.lms_token is not None:
        user.lms_token = clean_lms_token(req.lms_token)
        user.lms_token_updated_at = datetime.now(timezone.utc)
        user.lms_last_api_ok = None
        user.lms_last_error = ""

    db.commit()
    db.refresh(user)
    return {"user": serialize_user(db, user)}
