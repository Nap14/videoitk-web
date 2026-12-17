from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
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
    login_rate_limiter,
    require_admin,
    validate_password_strength,
    verify_password,
)
from app.models.entities import Invite, User
from app.services.google_calendar_service import inspect_calendar_status
from app.services.google_sheets_service import inspect_gradebook_status
from app.services.invite_service import create_invite, find_usable_invite, serialize_invite, take_invite_place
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
    password: str = Field(..., min_length=1, max_length=256)
    timezone: str = Field(default="Europe/Kyiv", max_length=64)
    invite_token: str = Field(default="", max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., max_length=256)
    new_password: str = Field(..., max_length=256)


class CreateInviteRequest(BaseModel):
    email: Optional[str] = Field(default=None, max_length=255)
    # teacher / admin: registration link; preview: reusable link to the demo (no account)
    role: Literal["teacher", "admin", "preview"] = "teacher"
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=30)
    # How many people may register with the link: only for teachers and without a fixed address
    max_uses: int = Field(default=1, ge=1, le=50)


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
        "calendar": inspect_calendar_status(user, db=db),
        "gradebook": inspect_gradebook_status(user, db=db),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.post(
    "/register",
    summary="Sign up with an invite",
    description=(
        "Needs the `invite_token` from an invite link. The role comes from the invite; the response already "
        "holds a sign-in token."
    ),
)
def register(req: RegisterRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Registration is invite-only: an admin creates a link in «Керування»."""
    invite = find_usable_invite(db, req.invite_token)
    no_invite = HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Реєстрація можлива лише за дійсним запрошенням від адміністратора",
    )
    if not invite:
        raise no_invite

    if invite.role == "preview":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Це посилання лише для перегляду: зареєструватися за ним не можна",
        )

    norm_email = req.email.strip().lower()
    if "@" not in norm_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Введіть коректну email-адресу")
    if invite.email and invite.email != norm_email:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Це запрошення створене для іншої email-адреси",
        )

    pw_error = validate_password_strength(req.password)
    if pw_error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pw_error)

    existing = db.query(User).filter(User.email == norm_email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Викладач із такою поштою вже зареєстрований")

    tz_obj = safe_zoneinfo(req.timezone, settings.DEFAULT_TIMEZONE)
    tz_key = getattr(tz_obj, "key", settings.DEFAULT_TIMEZONE)

    user = User(
        email=norm_email,
        name=req.name.strip(),
        password_hash=hash_password(req.password),
        role=invite.role or "teacher",
        timezone=tz_key,
    )
    db.add(user)
    db.flush()
    if not take_invite_place(db, invite, user):
        db.rollback()
        raise no_invite
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.email, user.role)
    return {"access_token": token, "user": serialize_user(db, user)}


@router.post(
    "/login",
    summary="Sign in and get a token",
    description=(
        "Returns `access_token`: paste it into **Authorize**. After 5 failed attempts in 15 minutes the "
        "answer is 429."
    ),
)
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)) -> Dict[str, Any]:
    norm_email = req.email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    keys = (f"email:{norm_email}", f"ip:{client_ip}")

    wait = login_rate_limiter.retry_after(*keys)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Забагато невдалих спроб входу. Спробуйте через {max(1, wait // 60)} хв.",
            headers={"Retry-After": str(wait)},
        )

    user = db.query(User).filter(User.email == norm_email).first()
    if not user or not verify_password(req.password, user.password_hash):
        login_rate_limiter.register_failure(*keys)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Невірна пошта або пароль")

    login_rate_limiter.reset(f"email:{norm_email}")

    token = create_access_token(user.id, user.email, user.role)
    return {"access_token": token, "user": serialize_user(db, user)}


@router.get("/me", summary="My account")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"user": serialize_user(db, user)}


@router.patch(
    "/profile",
    summary="Change the name, time zone or LMS token",
    description="Only the fields sent are changed. The school's LMS ID can be changed only by an admin.",
)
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


@router.post(
    "/change-password",
    summary="Change my password",
    description=(
        "At least 8 characters, with a letter and a digit. A forgotten password is reset with the "
        "`reset-password` CLI command."
    ),
)
def change_password(
    req: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if not verify_password(req.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Поточний пароль невірний")
    pw_error = validate_password_strength(req.new_password)
    if pw_error:
        raise HTTPException(status_code=400, detail=pw_error)
    user.password_hash = hash_password(req.new_password)
    db.commit()
    return {"changed": True}


# --- Invites ------------------------------------------------------------------------------------

@router.get(
    "/invites/{token}",
    summary="Check an invite",
    description="The sign-up page asks whether the link is still valid and takes the email from here.",
)
def check_invite(token: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Public: lets the registration page show whether a link is still valid (and prefill email)."""
    inv = find_usable_invite(db, token)
    if not inv:
        raise HTTPException(status_code=404, detail="Запрошення недійсне, вже використане або прострочене")
    return {
        "valid": True,
        "email": inv.email,
        "role": inv.role or "teacher",
        "expires_at": serialize_invite(inv)["expires_at"],
    }


@router.get("/invites", summary="The latest 100 invites")
def list_invites(user: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    items = db.query(Invite).order_by(Invite.id.desc()).limit(100).all()
    return {"invites": [serialize_invite(i) for i in items]}


@router.post(
    "/invites",
    summary="Create an invite",
    description=(
        "Roles: `teacher`, `admin` (superadmin only), `preview` (a demo without an account). `max_uses` "
        "above 1 works only for teachers and without an email. `token` is returned once: the database keeps "
        "only its hash."
    ),
)
def create_invite_endpoint(
    req: CreateInviteRequest,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if req.role == "admin" and not is_superadmin(user):
        raise HTTPException(status_code=403, detail="Запрошувати адміністраторів може лише суперадмін")
    # a preview link opens the demo for anyone who has it: it is not tied to an address
    email = None if req.role == "preview" else ((req.email or "").strip().lower() or None)
    if email:
        if "@" not in email:
            raise HTTPException(status_code=400, detail="Введіть коректну email-адресу")
        if db.query(User).filter(User.email == email).first():
            raise HTTPException(status_code=409, detail="Користувач із такою поштою вже існує")
    if req.max_uses > 1 and (email or req.role != "teacher"):
        raise HTTPException(status_code=400, detail="На кілька людей можна створити лише запрошення викладача без пошти")
    inv, raw = create_invite(
        db, user, email=email, expires_in_days=req.expires_in_days, role=req.role, max_uses=req.max_uses
    )
    # The raw token is returned ONCE; the frontend builds the link from its own origin.
    return {"invite": serialize_invite(inv), "token": raw}


@router.delete("/invites/{invite_id}", summary="Revoke an invite")
def revoke_invite(invite_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    inv = db.query(Invite).filter(Invite.id == invite_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Запрошення не знайдено")
    if inv.used_count < inv.max_uses and not inv.revoked_at:
        inv.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return {"invite": serialize_invite(inv)}
