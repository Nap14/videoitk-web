"""Baseline: schema as of the last pre-Alembic version (slots stored in UTC).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-05
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="teacher"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Europe/Kyiv"),
        sa.Column("lms_token_encrypted", sa.Text(), nullable=False, server_default=""),
        sa.Column("lms_token_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lms_last_api_ok", sa.Boolean(), nullable=True),
        sa.Column("lms_last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lms_last_error", sa.String(512), nullable=False, server_default=""),
        sa.Column("youtube_channel_title", sa.String(255), nullable=True),
        sa.Column("google_calendar_sync_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_id", "users", ["id"])
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "school_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lms_school_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("shared_youtube_channel_title", sa.String(255), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
    )

    op.create_table(
        "thumbnails",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("storage_filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(64), nullable=False, server_default="image/jpeg"),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("width", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("height", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("was_compressed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "name", name="uq_user_thumbnail_name"),
    )
    op.create_index("ix_thumbnails_id", "thumbnails", ["id"])
    op.create_index("ix_thumbnails_user_id", "thumbnails", ["user_id"])
    op.create_index("ix_thumbnails_is_shared", "thumbnails", ["is_shared"])

    op.create_table(
        "schedule_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day_of_week_utc", sa.String(16), nullable=False),
        sa.Column("start_time_utc", sa.Time(), nullable=False),
        sa.Column("source_timezone", sa.String(64), nullable=False, server_default="Europe/Kyiv"),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("course_name", sa.String(255), nullable=False),
        sa.Column("lms_course_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("thumbnail_id", sa.Integer(), sa.ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True),
        sa.Column("color", sa.String(32), nullable=False, server_default="#3b82f6"),
        sa.Column("external_event_series_id", sa.String(255), nullable=True),
        sa.UniqueConstraint("user_id", "day_of_week_utc", "start_time_utc", name="uq_user_day_time_utc"),
    )
    op.create_index("ix_schedule_slots_id", "schedule_slots", ["id"])
    op.create_index("ix_schedule_slots_user_id", "schedule_slots", ["user_id"])

    op.create_table(
        "upload_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("folder_name", sa.String(512), nullable=False),
        sa.Column("recording_dt_iso", sa.String(64), nullable=False, server_default=""),
        sa.Column("lesson_date_str", sa.String(32), nullable=False, server_default=""),
        sa.Column("timezone_used", sa.String(64), nullable=False, server_default="Europe/Kyiv"),
        sa.Column("course_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("part_suffix", sa.String(16), nullable=False, server_default=""),
        sa.Column("lms_course_id", sa.String(64), nullable=False, server_default=""),
        sa.Column("thumbnail_id", sa.Integer(), sa.ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True),
        sa.Column("youtube_video_id", sa.String(64), nullable=True),
        sa.Column("youtube_url", sa.String(255), nullable=True),
        sa.Column("youtube_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("youtube_details", sa.String(512), nullable=False, server_default=""),
        sa.Column("resumable_upload_url", sa.Text(), nullable=True),
        sa.Column("lms_lesson_name", sa.String(255), nullable=True),
        sa.Column("lms_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("lms_details", sa.String(512), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_upload_records_id", "upload_records", ["id"])
    op.create_index("ix_upload_records_user_id", "upload_records", ["user_id"])
    op.create_index("ix_upload_records_folder_name", "upload_records", ["folder_name"])


def downgrade() -> None:
    op.drop_table("upload_records")
    op.drop_table("schedule_slots")
    op.drop_table("thumbnails")
    op.drop_table("school_settings")
    op.drop_table("users")
