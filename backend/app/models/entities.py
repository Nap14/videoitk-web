from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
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

    # Google Calendar integration metadata (OAuth tokens live in encrypted secret_store)
    google_calendar_sync_enabled = Column(Boolean, default=False, nullable=False)
    google_calendar_id = Column(String(255), default="primary", nullable=False)
    google_calendar_name = Column(String(255), nullable=True)
    google_calendar_email = Column(String(255), nullable=True)

    # Google Sheets gradebook metadata (OAuth tokens live in encrypted secret_store)
    google_sheets_id = Column(String(255), default="", nullable=False)
    google_sheets_title = Column(String(255), nullable=True)
    google_sheets_email = Column(String(255), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    thumbnails = relationship("Thumbnail", back_populates="user", cascade="all, delete-orphan")
    schedule_slots = relationship("ScheduleSlot", back_populates="user", cascade="all, delete-orphan")
    upload_records = relationship("UploadRecord", back_populates="user", cascade="all, delete-orphan")
    course_aliases = relationship("CourseAlias", back_populates="user", cascade="all, delete-orphan")
    features = relationship("UserFeature", cascade="all, delete-orphan")

    @property
    def lms_token(self) -> str:
        return decrypt_str(self.lms_token_encrypted or "")

    @lms_token.setter
    def lms_token(self, plaintext: str) -> None:
        self.lms_token_encrypted = encrypt_str(plaintext or "")


class UserFeature(Base):
    """A feature the superadmin turned on for this account (app/core/features.py). No row = off."""
    __tablename__ = "user_features"
    __table_args__ = (UniqueConstraint("user_id", "feature", name="uq_user_feature"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    feature = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SchoolSettings(Base):
    """Global school-wide configuration managed only by admin / superadmin."""
    __tablename__ = "school_settings"

    id = Column(Integer, primary_key=True, default=1)
    lms_school_id = Column(String(64), default="", nullable=False)
    shared_youtube_channel_title = Column(String(255), nullable=True)
    calendar_admin_email = Column(String(255), default="", nullable=False)
    gemini_api_key_encrypted = Column(Text, default="", nullable=False)  # Fernet, set by admin in the UI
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
    """
    A recurring weekly lesson stored as WALL-CLOCK time in its own timezone (normally the school's,
    e.g. 'Tuesday 18:00 Europe/Kyiv'). Converting to UTC/teacher time happens per concrete date, so DST
    changes and teacher travel never shift the lesson.
    """
    __tablename__ = "schedule_slots"
    __table_args__ = (UniqueConstraint("user_id", "day_of_week", "start_time", name="uq_user_day_time"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    day_of_week = Column(String(16), nullable=False)  # Monday .. Sunday, in `timezone`
    start_time = Column(Time, nullable=False)          # wall-clock time in `timezone`
    timezone = Column(String(64), nullable=False, default="Europe/Kyiv")

    duration_minutes = Column(Integer, nullable=False, default=50)
    course_name = Column(String(255), nullable=False)
    lms_course_id = Column(String(64), nullable=False, default="")

    thumbnail_id = Column(Integer, ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True)

    color = Column(String(32), nullable=False, default="#3b82f6")
    external_event_series_id = Column(String(255), nullable=True)
    # Tab of the teacher's Google Sheets gradebook for this course ("Unity Pro пн+ср 20:00"); the same on
    # every slot of one course_name
    gradebook_sheet_tab = Column(String(255), nullable=False, default="")

    user = relationship("User", back_populates="schedule_slots")
    thumbnail = relationship("Thumbnail")


class Invite(Base):
    """Registration link created by an admin, for one or several people. Only the SHA-256 of the token is stored."""
    __tablename__ = "invites"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    email = Column(String(255), nullable=True)  # optional: lock the invite to one address
    role = Column(String(32), nullable=False, default="teacher")
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    max_uses = Column(Integer, nullable=False, default=1, server_default="1")
    used_count = Column(Integer, nullable=False, default=0, server_default="0")
    # the latest registration
    used_at = Column(DateTime(timezone=True), nullable=True)
    used_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)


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
    # Which file was uploaded: tells a new video saved under an old name from the uploaded one
    file_size_bytes = Column(BigInteger, nullable=True)
    file_fingerprint = Column(String(64), nullable=True)  # sha256(size:mtime_ms), see file_fingerprint()

    lms_lesson_name = Column(String(255), nullable=True)
    lms_status = Column(String(32), nullable=False, default="pending")
    lms_details = Column(String(512), nullable=False, default="")
    # The error the superadmin marked as solved; a different error, or a new failed LMS sync, is shown again
    resolved_problem = Column(String(512), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="upload_records")


class CourseAlias(Base):
    """
    Persistent mapping from a Google Calendar event title (or recurring series ID) to the canonical
    YouTube/Playlist course name, SendPulse LMS course ID, thumbnail, or 'ignored' (personal event) flag.
    """
    __tablename__ = "course_aliases"
    __table_args__ = (UniqueConstraint("user_id", "alias_key", name="uq_user_alias_key"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    # Normalized lowercase calendar event summary
    alias_key = Column(String(255), nullable=False, index=True)
    raw_title = Column(String(255), nullable=False, default="")
    external_series_id = Column(String(255), nullable=True, index=True)

    # When True, events with this title/series are skipped (non-lesson personal events)
    is_ignored = Column(Boolean, nullable=False, default=False)

    course_name = Column(String(255), nullable=False, default="")
    lms_course_id = Column(String(64), nullable=False, default="")
    thumbnail_id = Column(Integer, ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True)
    color = Column(String(32), nullable=False, default="#3b82f6")

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="course_aliases")
    thumbnail = relationship("Thumbnail")


class GradebookIgnoredLesson(Base):
    """A gradebook date the teacher marked as 'no lesson' (holiday, cancelled): never reported as a debt."""
    __tablename__ = "gradebook_ignored_lessons"
    __table_args__ = (UniqueConstraint("user_id", "sheet_tab", "date_label", name="uq_user_tab_ignored_date"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    sheet_tab = Column(String(255), nullable=False)
    date_label = Column(String(32), nullable=False)  # ISO date; the sheet's own "02.12" only if its year is unknown
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ErrorGuide(Base):
    """What a teacher should do about an error; the superadmin edits these in «Керування»."""
    __tablename__ = "error_guides"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(120), nullable=False)
    phrases = Column(Text, nullable=False)  # one per line: a guide fits an error whose text has any of them
    steps = Column(Text, nullable=False)  # one per line
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


# --- Length guard -----------------------------------------------------------------------------
# SQLite ignores VARCHAR(n) limits, PostgreSQL rejects longer values with an error (e.g. a long
# YouTube error message in youtube_details would turn a finished upload into a 500). Every mapped
# string column is cut to its declared length before INSERT/UPDATE.
from sqlalchemy import event  # noqa: E402
from sqlalchemy import inspect as sa_inspect  # noqa: E402
from sqlalchemy.orm import Mapper  # noqa: E402


def fit_to_column(value, column):  # type: ignore[no-untyped-def]
    length = getattr(column.type, "length", None)
    if isinstance(value, str) and length and len(value) > length:
        return value[: max(length - 1, 0)] + "…"
    return value


def _truncate_strings(_mapper, _conn, target) -> None:  # type: ignore[no-untyped-def]
    for attr in sa_inspect(target).mapper.column_attrs:
        for col in attr.columns:
            if isinstance(col.type, String):
                v = getattr(target, attr.key, None)
                fitted = fit_to_column(v, col)
                if fitted is not v:
                    setattr(target, attr.key, fitted)


event.listen(Mapper, "before_insert", _truncate_strings)
event.listen(Mapper, "before_update", _truncate_strings)
