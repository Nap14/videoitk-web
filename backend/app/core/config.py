from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger("videoitk.config")

# Values that were ever shipped as defaults/examples in this repo. They are public knowledge,
# so they must never be used as an active secret (they are still accepted for *decrypting*
# legacy data, see secret_store.LEGACY_ENCRYPTION_SECRETS).
KNOWN_WEAK_SECRETS = {
    "change-me-in-production-videoitk-secret-key",
    "change-this-secret-in-production",
    "super-secret-random-key-change-me",
    "another-strong-secret-encryption-key-change-me",
}
MIN_SECRET_LENGTH = 32


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines) so local runs pick up the repo-root .env without extra deps.
    Real environment variables always win."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _resolve_secret(env_name: str, persist_path: Path) -> str:
    """
    1. If the env var is set, validate it (fail fast on known/short values).
    2. Otherwise generate a strong random secret once and persist it in DATA_DIR/secrets (0600),
       so a fresh install is never running with a publicly known key.
    """
    value = os.getenv(env_name, "").strip()
    if value:
        if value in KNOWN_WEAK_SECRETS:
            raise RuntimeError(
                f"{env_name} має значення-приклад з репозиторію. Згенеруйте новий: "
                f"python -c \"import secrets; print(secrets.token_urlsafe(48))\""
            )
        if len(value) < MIN_SECRET_LENGTH:
            raise RuntimeError(f"{env_name} закороткий (мінімум {MIN_SECRET_LENGTH} символи).")
        return value

    persist_path.parent.mkdir(parents=True, exist_ok=True)
    if persist_path.is_file():
        stored = persist_path.read_text(encoding="utf-8").strip()
        if len(stored) >= MIN_SECRET_LENGTH:
            return stored

    generated = secrets.token_urlsafe(48)
    persist_path.write_text(generated, encoding="utf-8")
    try:
        os.chmod(persist_path, 0o600)
    except OSError:
        pass
    logger.warning(
        "%s не задано — згенеровано випадковий ключ і збережено у %s. "
        "Для продакшну задайте його явно у змінних середовища та зробіть резервну копію.",
        env_name,
        persist_path,
    )
    return generated


class Settings:
    def __init__(self) -> None:
        base_dir = Path(__file__).resolve().parents[2]  # backend/
        _load_dotenv(base_dir.parent / ".env")
        _load_dotenv(base_dir / ".env")

        self.DATA_DIR: Path = Path(os.getenv("DATA_DIR", str(base_dir / "data")))
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)

        dist = os.getenv("FRONTEND_DIST", "").strip()
        self.FRONTEND_DIST: Optional[Path] = Path(dist) if dist else None
        if self.FRONTEND_DIST is not None and not (self.FRONTEND_DIST / "index.html").is_file():
            raise RuntimeError(f"FRONTEND_DIST={dist}: немає index.html (зберіть фронтенд: npm run build)")

        default_db = f"sqlite:///{self.DATA_DIR / 'videoitk.db'}"
        self.DATABASE_URL: str = os.getenv("DATABASE_URL", "").strip() or default_db

        secrets_dir = self.DATA_DIR / "secrets"
        self.JWT_SECRET: str = _resolve_secret("JWT_SECRET", secrets_dir / ".jwt_secret")
        self.SECRET_ENCRYPTION_KEY: str = _resolve_secret(
            "SECRET_ENCRYPTION_KEY", secrets_dir / ".encryption_key"
        )
        if self.JWT_SECRET == self.SECRET_ENCRYPTION_KEY:
            raise RuntimeError("JWT_SECRET і SECRET_ENCRYPTION_KEY мають бути різними.")

        self.JWT_ALGORITHM: str = "HS256"
        self.JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", str(60 * 24 * 14)))  # 14 days

        raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:8080,http://127.0.0.1:5173")
        self.CORS_ORIGINS: List[str] = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]

        # Public URL of the deployed app (e.g. https://video.school.ua). When set it is used for the
        # Google OAuth redirect_uri instead of trusting the request's Host header.
        self.PUBLIC_BASE_URL: Optional[str] = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/") or None

        # Login and password of the API docs (/docs). Without both the page does not exist.
        self.SWAGGER_LOGIN: str = os.getenv("SWAGGER_LOGIN", "").strip()
        self.SWAGGER_PASSWORD: str = os.getenv("SWAGGER_PASSWORD", "").strip()

        self.DEFAULT_TIMEZONE: str = os.getenv("DEFAULT_TIMEZONE", "Europe/Kyiv")
        # Timezone in which the school defines lessons ("по Україні"). Slots are stored as wall-clock
        # time in this zone so DST and teacher travel never shift them.
        self.SCHOOL_TIMEZONE: str = os.getenv("SCHOOL_TIMEZONE", "Europe/Kyiv")
        self.DEFAULT_SCHOOL_ID: str = os.getenv("DEFAULT_SCHOOL_ID", "")

        self.INVITE_EXPIRE_DAYS: int = int(os.getenv("INVITE_EXPIRE_DAYS", "7"))
        self.MAX_THUMBNAIL_UPLOAD_BYTES: int = 20 * 1024 * 1024

        # «Статистика» → disk: what the hosting plan allows (0 = unknown), the folder the plan counts, backups
        self.STORAGE_LIMIT_MB: int = int(os.getenv("STORAGE_LIMIT_MB", "").strip() or 0)
        storage_root = os.getenv("STORAGE_ROOT", "").strip()
        self.STORAGE_ROOT: Optional[Path] = Path(storage_root) if storage_root else None
        backup_dir = os.getenv("BACKUP_DIR", "").strip()
        self.BACKUP_DIR: Optional[Path] = Path(backup_dir) if backup_dir else None

        # Optional shared YouTube credentials at data/shared/ for single-channel school mode
        self.SHARED_DIR: Path = self.DATA_DIR / "shared"
        self.SHARED_DIR.mkdir(parents=True, exist_ok=True)

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    def user_thumbnails_dir(self, user_id: int) -> Path:
        p = self.DATA_DIR / "users" / str(user_id) / "thumbnails"
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
