from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Deque, Dict, Optional

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.entities import User

bearer_scheme = HTTPBearer(auto_error=False, description="`access_token` from the response of POST /api/auth/login")


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(user_id: int, email: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "purpose": "session",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not creds or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Необхідна авторизація")

    try:
        payload = jwt.decode(creds.credentials, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        if payload.get("purpose", "session") != "session":
            raise ValueError("not a session token")
        user_id = int(payload["sub"])
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Сесія недійсна або закінчилась") from None

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Користувача не знайдено")
    return user


def is_admin(user: User) -> bool:
    return user.role in ("admin", "superadmin")


def is_superadmin(user: User) -> bool:
    return user.role == "superadmin"


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_admin(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ця дія доступна лише адміністратору або суперадміну",
        )
    return user


def require_superadmin(user: User = Depends(get_current_user)) -> User:
    if not is_superadmin(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Потрібні права суперадміна",
        )
    return user


# --- Password policy -------------------------------------------------------------------------

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_BYTES = 72  # bcrypt silently ignores everything after 72 bytes


def validate_password_strength(password: str) -> Optional[str]:
    """Returns an error message (Ukrainian) or None if the password is acceptable."""
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"Пароль має містити щонайменше {PASSWORD_MIN_LENGTH} символів"
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:
        return "Пароль задовгий (максимум 72 байти — приблизно 72 латинські або 36 кириличних символів)"
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "Пароль має містити хоча б одну літеру та одну цифру"
    if password.strip() != password:
        return "Пароль не може починатися або закінчуватися пробілом"
    return None


# --- Login brute-force protection (in-memory: fine for a single backend process) -----------------

LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 15 * 60


class LoginRateLimiter:
    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES, window_seconds: int = LOGIN_WINDOW_SECONDS):
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> Deque[float]:
        q = self._failures[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def retry_after(self, *keys: str) -> int:
        """Seconds until a new attempt is allowed (0 = allowed now)."""
        now = time.monotonic()
        wait = 0
        with self._lock:
            for key in keys:
                q = self._prune(key, now)
                if len(q) >= self.max_failures:
                    wait = max(wait, int(self.window - (now - q[0])) + 1)
        return wait

    def register_failure(self, *keys: str) -> None:
        now = time.monotonic()
        with self._lock:
            for key in keys:
                self._prune(key, now).append(now)

    def reset(self, *keys: str) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)


login_rate_limiter = LoginRateLimiter()


# --- Purpose-bound short-lived tokens (OAuth state, thumbnail image links) -----------------------

OAUTH_STATE_TTL_SECONDS = 10 * 60
THUMBNAIL_LINK_TTL_SECONDS = 12 * 3600


def create_purpose_token(purpose: str, data: Dict[str, Any], ttl_seconds: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        **data,
        "purpose": purpose,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_purpose_token(token: str, purpose: str) -> Optional[Dict[str, Any]]:
    """Returns the payload if the token is valid, unexpired and was issued for `purpose`."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    if payload.get("purpose") != purpose:
        return None
    return payload
