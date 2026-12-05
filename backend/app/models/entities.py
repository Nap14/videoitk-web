from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.core.secret_store import decrypt_str, encrypt_str


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)

    # 'teacher' | 'admin' | 'superadmin'
    role = Column(String(32), default="teacher", nullable=False)

    # Active display & recording timezone for this teacher
    timezone = Column(String(64), default="Europe/Kyiv", nullable=False)

    # Per-teacher SendPulse LMS token (encrypted at rest via Fernet)
    lms_token_encrypted = Column(Text, default="", nullable=False)
    lms_token_updated_at = Column(DateTime(timezone=True), nullable=True)
    lms_last_api_ok = Column(Boolean, nullable=True)
    lms_last_checked_at = Column(DateTime(timezone=True), nullable=True)
    lms_last_error = Column(String(512), default="", nullable=False)

    # Non-sensitive display metadata only (actual OAuth secrets/tokens live in encrypted secret_store)
    youtube_channel_title = Column(String(255), nullable=True)

    # Placeholder for v2 Google Calendar integration
    google_calendar_sync_enabled = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    thumbnails = relationship("Thumbnail", back_populates="user", cascade="all, delete-orphan")
    schedule_slots = relationship("ScheduleSlot", back_populates="user", cascade="all, delete-orphan")
    upload_records = relationship("UploadRecord", back_populates="user", cascade="all, delete-orphan")

    @property
    def lms_token(self) -> str:
        return decrypt_str(self.lms_token_encrypted or "")

    @lms_token.setter
    def lms_token(self, plaintext: str) -> None:
        self.lms_token_encrypted = encrypt_str(plaintext or "")


class SchoolSettings(Base):
    """Global school-wide configuration managed only by admin / superadmin."""
    __tablename__ = "school_settings"

    id = Column(Integer, primary_key=True, default=1)
    lms_school_id = Column(String(64), default="", nullable=False)
    shared_youtube_channel_title = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    updated_by_user_id = Column(Integer, nullable=True)


class Thumbnail(Base):
    __tablename__ = "thumbnails"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_user_thumbnail_name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)  # e.g. "GS.png", "python.jpg"
    storage_filename = Column(String(255), nullable=False)
    mime_type = Column(String(64), nullable=False, default="image/jpeg")
    size_bytes = Column(Integer, nullable=False, default=0)
    width = Column(Integer, nullable=False, default=0)
    height = Column(Integer, nullable=False, default=0)
    was_compressed = Column(Boolean, nullable=False, default=False)
    is_shared = Column(Boolean, nullable=False, default=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="thumbnails")


class ScheduleSlot(Base):
    __tablename__ = "schedule_slots"
    __table_args__ = (UniqueConstraint("user_id", "day_of_week_utc", "start_time_utc", name="uq_user_day_time_utc"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    # Stored strictly in UTC using proper SQL TIME type
    day_of_week_utc = Column(String(16), nullable=False)  # Monday .. Sunday (in UTC)
    start_time_utc = Column(Time, nullable=False)         # SQL TIME in UTC (e.g. 15:00:00)

    # Reference timezone in which the slot was defined (e.g. 'Europe/Kyiv' for school/GCal or teacher's TZ)
    source_timezone = Column(String(64), nullable=False, default="Europe/Kyiv")

    duration_minutes = Column(Integer, nullable=False, default=50)
    course_name = Column(String(255), nullable=False)
    lms_course_id = Column(String(64), nullable=False, default="")

    # Pure relational FK to thumbnails(id) — no duplicated filename column
    thumbnail_id = Column(Integer, ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True)

    color = Column(String(32), nullable=False, default="#3b82f6")
    external_event_series_id = Column(String(255), nullable=True)

    user = relationship("User", back_populates="schedule_slots")
    thumbnail = relationship("Thumbnail")


class UploadRecord(Base):
    __tablename__ = "upload_records"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    folder_name = Column(String(512), nullable=False, index=True)
    recording_dt_iso = Column(String(64), nullable=False, default="")
    lesson_date_str = Column(String(32), nullable=False, default="")  # dd.mm.YYYY HH:MM
    timezone_used = Column(String(64), nullable=False, default="Europe/Kyiv")

    course_name = Column(String(255), nullable=False, default="")
    part_suffix = Column(String(16), nullable=False, default="")
    lms_course_id = Column(String(64), nullable=False, default="")
    thumbnail_id = Column(Integer, ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True)

    youtube_video_id = Column(String(64), nullable=True)
    youtube_url = Column(String(255), nullable=True)
    youtube_status = Column(String(32), nullable=False, default="pending")
    youtube_details = Column(String(512), nullable=False, default="")
    resumable_upload_url = Column(Text, nullable=True)

    lms_lesson_name = Column(String(255), nullable=True)
    lms_status = Column(String(32), nullable=False, default="pending")
    lms_details = Column(String(512), nullable=False, default="")

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="upload_records")
