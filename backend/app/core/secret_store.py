from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import KNOWN_WEAK_SECRETS, settings

logger = logging.getLogger("videoitk.secrets")

# Keys that older versions derived the Fernet key from (old default JWT secrets / .env examples).
# Used ONLY to decrypt legacy data, which is then re-encrypted with the current key at startup.
LEGACY_ENCRYPTION_SECRETS: List[str] = sorted(KNOWN_WEAK_SECRETS)

FERNET_TOKEN_PREFIX = "gAAAAA"  # noqa: S105 (Fernet token prefix, not a password)


def _derive_key(raw_secret: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(raw_secret.encode("utf-8")).digest())


def _legacy_secrets() -> List[str]:
    extra = os.getenv("LEGACY_ENCRYPTION_KEYS", "")  # comma separated, for manual key rotation
    candidates = [s.strip() for s in extra.split(",") if s.strip()]
    # Before this version the encryption key defaulted to JWT_SECRET
    candidates.append(settings.JWT_SECRET)
    candidates.extend(LEGACY_ENCRYPTION_SECRETS)
    return [c for c in dict.fromkeys(candidates) if c != settings.SECRET_ENCRYPTION_KEY]


def _current_fernet() -> Fernet:
    return Fernet(_derive_key(settings.SECRET_ENCRYPTION_KEY))


def _decrypting_fernet() -> MultiFernet:
    return MultiFernet([_current_fernet(), *[Fernet(_derive_key(s)) for s in _legacy_secrets()]])


def encrypt_str(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _current_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_str(ciphertext: str) -> str:
    """
    Decrypts a value. Values that are not Fernet tokens are treated as legacy plaintext (stored before
    encryption existed). A Fernet token that no known key can open returns "" and is logged — it is
    never passed on as if it were the secret itself.
    """
    if not ciphertext:
        return ""
    if not ciphertext.startswith(FERNET_TOKEN_PREFIX):
        return ciphertext
    try:
        return _decrypting_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken:
        logger.error(
            "Не вдалося розшифрувати секрет: ключ SECRET_ENCRYPTION_KEY змінився? "
            "Додайте старий ключ у LEGACY_ENCRYPTION_KEYS або введіть секрет заново."
        )
        return ""


def needs_reencryption(ciphertext: str) -> bool:
    """True if the value is plaintext or encrypted with a legacy key."""
    if not ciphertext:
        return False
    if not ciphertext.startswith(FERNET_TOKEN_PREFIX):
        return True
    try:
        _current_fernet().decrypt(ciphertext.encode("ascii"))
        return False
    except InvalidToken:
        return True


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
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(enc, encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)  # atomic: concurrent readers never see a half-written file


def _read_encrypted_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        raw = path.read_text(encoding="utf-8").strip()
        dec = decrypt_str(raw)
        if not dec:
            return None
        parsed = json.loads(dec)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        logger.exception("Не вдалося прочитати зашифрований файл %s", path.name)
        return None


def reencrypt_secret_files() -> int:
    """Re-encrypts every *.enc file that is still encrypted with a legacy key. Returns count."""
    count = 0
    for path in _secrets_dir().rglob("*.enc"):
        raw = path.read_text(encoding="utf-8").strip()
        if needs_reencryption(raw):
            data = _read_encrypted_json(path)
            if data is not None:
                _write_encrypted_json(path, data)
                count += 1
    return count


# --- Google OAuth Client (ONLY from environment variables; never stored in DB or on disk) ---

def get_google_client_secret() -> Optional[Dict[str, Any]]:
    """Builds the OAuth client config from GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET (.env)."""
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if not (client_id and client_secret):
        return None
    return {
        "web": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }


# --- Per-User Google Calendar OAuth Token Vault ---

def _user_calendar_token_path(user_id: int) -> Path:
    return _secrets_dir() / "users" / f"user_{user_id}_calendar_token.enc"


def get_user_calendar_token(user_id: int) -> Optional[Dict[str, Any]]:
    return _read_encrypted_json(_user_calendar_token_path(user_id))


def save_user_calendar_token(user_id: int, data: Dict[str, Any]) -> None:
    _write_encrypted_json(_user_calendar_token_path(user_id), data)


def delete_user_calendar_token(user_id: int) -> None:
    p = _user_calendar_token_path(user_id)
    if p.exists():
        p.unlink(missing_ok=True)


# --- Per-User Google Sheets (gradebook) OAuth Token Vault ---

def _user_sheets_token_path(user_id: int) -> Path:
    return _secrets_dir() / "users" / f"user_{user_id}_sheets_token.enc"


def get_user_sheets_token(user_id: int) -> Optional[Dict[str, Any]]:
    return _read_encrypted_json(_user_sheets_token_path(user_id))


def save_user_sheets_token(user_id: int, data: Dict[str, Any]) -> None:
    _write_encrypted_json(_user_sheets_token_path(user_id), data)


def delete_user_sheets_token(user_id: int) -> None:
    p = _user_sheets_token_path(user_id)
    if p.exists():
        p.unlink(missing_ok=True)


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
        except Exception as exc:
            logger.warning("Legacy shared YouTube token not migrated: %s", exc)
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
