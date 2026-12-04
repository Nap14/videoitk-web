from __future__ import annotations

import os
from pathlib import Path
from typing import List


class Settings:
    def __init__(self) -> None:
        base_dir = Path(__file__).resolve().parents[2]
        self.DATA_DIR: Path = Path(os.getenv("DATA_DIR", str(base_dir / "data")))
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)

        default_db = f"sqlite:///{self.DATA_DIR / 'videoitk.db'}"
        self.DATABASE_URL: str = os.getenv("DATABASE_URL", default_db)

        self.JWT_SECRET: str = os.getenv("JWT_SECRET", "change-me-in-production-videoitk-secret-key")
        self.JWT_ALGORITHM: str = "HS256"
        self.JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", str(60 * 24 * 14)))  # 14 days

        raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:8080,http://127.0.0.1:5173")
        self.CORS_ORIGINS: List[str] = [o.strip() for o in raw_origins.split(",") if o.strip()]

        self.DEFAULT_TIMEZONE: str = os.getenv("DEFAULT_TIMEZONE", "Europe/Kyiv")
        self.DEFAULT_SCHOOL_ID: str = os.getenv("DEFAULT_SCHOOL_ID", "")

        # Optional shared YouTube credentials at data/shared/ for single-channel school mode
        self.SHARED_DIR: Path = self.DATA_DIR / "shared"
        self.SHARED_DIR.mkdir(parents=True, exist_ok=True)

    def user_thumbnails_dir(self, user_id: int) -> Path:
        p = self.DATA_DIR / "users" / str(user_id) / "thumbnails"
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
