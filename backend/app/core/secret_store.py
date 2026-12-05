from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _get_fernet() -> Fernet:
    """Derive a 32-byte Fernet key from SECRET_KEY / JWT_SECRET."""
    raw_secret = os.getenv("SECRET_ENCRYPTION_KEY") or settings.JWT_SECRET
    digest = hashlib.sha256(raw_secret.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_str(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_str(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, Exception):
        # Graceful fallback if legacy plaintext value was stored before encryption upgrade
        return ciphertext


def _secrets_dir() -> Path:
    d = settings.DATA_DIR / "secrets"
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def _write_encrypted_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    enc = encrypt_str(json.dumps(data))
    path.write_text(enc, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _read_encrypted_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        raw = path.read_text(encoding="utf-8").strip()
        dec = decrypt_str(raw)
        parsed = json.loads(dec)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


# --- Google OAuth Client Secret (Env vars primary, encrypted file secondary, never in DB) ---

def _client_secret_enc_path() -> Path:
    return _secrets_dir() / "google_client_secret.enc"


def get_google_client_secret() -> Optional[Dict[str, Any]]:
    # 1. Check standard environment variables first (12-factor best practice)
    env_client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    env_client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if env_client_id and env_client_secret:
        return {
            "web": {
                "client_id": env_client_id,
                "client_secret": env_client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        }

    # 2. Check encrypted secret file on disk
    enc_data = _read_encrypted_json(_client_secret_enc_path())
    if enc_data:
        return enc_data

    # 3. Migrate legacy plaintext file in data/shared/client_secret.json if present
    legacy_path = settings.SHARED_DIR / "client_secret.json"
    if legacy_path.exists():
        try:
            parsed = json.loads(legacy_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                save_google_client_secret(parsed)
                legacy_path.unlink(missing_ok=True)
                return parsed
        except Exception:
            pass

    return None


def save_google_client_secret(data: Dict[str, Any]) -> None:
    _write_encrypted_json(_client_secret_enc_path(), data)


# --- YouTube OAuth Token Vault (Shared School Channel & Optional Per-User Channel) ---

def _shared_yt_token_path() -> Path:
    return _secrets_dir() / "shared_youtube_token.enc"


def _user_yt_token_path(user_id: int) -> Path:
    return _secrets_dir() / "users" / f"user_{user_id}_youtube_token.enc"


def get_shared_youtube_token() -> Optional[Dict[str, Any]]:
    data = _read_encrypted_json(_shared_yt_token_path())
    if data:
        return data

    legacy = settings.SHARED_DIR / "token.json"
    if legacy.exists():
        try:
            parsed = json.loads(legacy.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                save_shared_youtube_token(parsed)
                legacy.unlink(missing_ok=True)
                return parsed
        except Exception:
            pass
    return None


def save_shared_youtube_token(data: Dict[str, Any]) -> None:
    _write_encrypted_json(_shared_yt_token_path(), data)


def get_user_youtube_token(user_id: int) -> Optional[Dict[str, Any]]:
    return _read_encrypted_json(_user_yt_token_path(user_id))


def save_user_youtube_token(user_id: int, data: Dict[str, Any]) -> None:
    _write_encrypted_json(_user_yt_token_path(user_id), data)


def delete_user_youtube_token(user_id: int) -> None:
    p = _user_yt_token_path(user_id)
    if p.exists():
        p.unlink(missing_ok=True)
