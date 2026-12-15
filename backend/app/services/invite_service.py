from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import Invite, User


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    # SQLite returns naive datetimes even for timezone=True columns
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def create_invite(
    db: Session,
    created_by: User,
    email: Optional[str] = None,
    expires_in_days: Optional[int] = None,
    role: str = "teacher",
    max_uses: int = 1,
) -> Tuple[Invite, str]:
    """Returns (invite, raw_token). The raw token is shown once and never stored."""
    raw = secrets.token_urlsafe(32)
    days = expires_in_days or settings.INVITE_EXPIRE_DAYS
    inv = Invite(
        token_hash=_hash(raw),
        email=(email or "").strip().lower() or None,
        role=role,
        max_uses=max_uses,
        created_by_user_id=created_by.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=days),
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return inv, raw


def invite_status(inv: Invite) -> str:
    if inv.revoked_at:
        return "revoked"
    if inv.used_count >= inv.max_uses:
        return "used"
    exp = _aware(inv.expires_at)
    if exp and exp <= datetime.now(timezone.utc):
        return "expired"
    return "active"


def find_usable_invite(db: Session, raw_token: str) -> Optional[Invite]:
    if not raw_token:
        return None
    inv = db.query(Invite).filter(Invite.token_hash == _hash(raw_token.strip())).first()
    if not inv or invite_status(inv) != "active":
        return None
    return inv


def take_invite_place(db: Session, inv: Invite, user: User) -> bool:
    """
    Counts one registration, in the caller's transaction. False: the last place was taken or the link was
    revoked meanwhile. One UPDATE with the condition inside, so simultaneous registrations cannot exceed the limit.
    """
    res = db.execute(
        update(Invite)
        .where(Invite.id == inv.id, Invite.used_count < Invite.max_uses, Invite.revoked_at.is_(None))
        .values(used_count=Invite.used_count + 1, used_at=datetime.now(timezone.utc), used_by_user_id=user.id)
        .execution_options(synchronize_session=False)
    )
    return bool(res.rowcount)


def serialize_invite(inv: Invite) -> dict:
    return {
        "id": inv.id,
        "email": inv.email,
        "role": inv.role,
        "status": invite_status(inv),
        "created_at": _aware(inv.created_at).isoformat() if inv.created_at else None,
        "expires_at": _aware(inv.expires_at).isoformat() if inv.expires_at else None,
        "used_at": _aware(inv.used_at).isoformat() if inv.used_at else None,
        "used_by_user_id": inv.used_by_user_id,
        "max_uses": inv.max_uses,
        "used_count": inv.used_count,
    }
