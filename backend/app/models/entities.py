from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)

    # Ready for v2 Admin integration without breaking schema
    role = Column(String(32), default="teacher", nullable=False)

    # Timezone configured by teacher for schedule & recordings
    timezone = Column(String(64), default="Europe/Kyiv", nullable=False)

    # Per-teacher SendPulse LMS settings
    lms_school_id = Column(String(64), default="", nullable=False)
    lms_token = Column(Text, default="", nullable=False)
    lms_token_updated_at = Column(DateTime(timezone=True), nullable=True)
    lms_last_api_ok = Column(Boolean, nullable=True)
    lms_last_checked_at = Column(DateTime(timezone=True), nullable=True)
    lms_last_error = Column(String(512), default="", nullable=False)

    # Per-teacher YouTube OAuth settings (with fallback to shared school channel if empty)
    youtube_client_secret_json = Column(Text, nullable=True)
    youtube_token_json = Column(Text, nullable=True)
    youtube_channel_title = Column(String(255), nullable=True)

    # Placeholder for v2 Google Calendar integration (filtering school@example.com invites)
    google_calendar_sync_enabled = Column(Boolean, default=False, nullable=False)
    schedule_utc_migrated = Column(Boolean, default=True, nullable=False)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    thumbnails = relationship("Thumbnail", back_populates="user", cascade="all, delete-orphan")
    schedule_slots = relationship("ScheduleSlot", back_populates="user", cascade="all, delete-orphan")
    upload_records = relationship("UploadRecord", back_populates="user", cascade="all, delete-orphan")


class SchoolSettings(Base):
    """Global school-wide configuration managed only by admin / superadmin."""
    __tablename__ = "school_settings"

    id = Column(Integer, primary_key=True, default=1)
    lms_school_id = Column(String(64), default="", nullable=False)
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
    __table_args__ = (UniqueConstraint("user_id", "day_of_week", "start_time", name="uq_user_day_time"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    day_of_week = Column(String(16), nullable=False)  # Monday .. Sunday
    start_time = Column(String(8), nullable=False)    # HH:MM
    duration_minutes = Column(Integer, nullable=False, default=50)
    course_name = Column(String(255), nullable=False)
    lms_course_id = Column(String(64), nullable=False, default="")
    thumbnail_id = Column(Integer, ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True)
    thumbnail_name_hint = Column(String(255), nullable=False, default="")
    color = Column(String(32), nullable=False, default="#3b82f6")
    # Ready for v2 Google Calendar recurringEventId linkage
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
