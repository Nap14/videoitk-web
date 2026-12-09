"""Add Google Calendar metadata on users, calendar_admin_email on school_settings, and course_aliases table.

Revision ID: 0003_gcal_and_aliases
Revises: 0002_local_time_slots
Create Date: 2026-12-08
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_gcal_and_aliases"
down_revision = "0002_local_time_slots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())

    user_cols = {c["name"] for c in insp.get_columns("users")}
    with op.batch_alter_table("users") as batch:
        if "google_calendar_id" not in user_cols:
            batch.add_column(
                sa.Column("google_calendar_id", sa.String(255), nullable=False, server_default="primary")
            )
        if "google_calendar_name" not in user_cols:
            batch.add_column(sa.Column("google_calendar_name", sa.String(255), nullable=True))
        if "google_calendar_email" not in user_cols:
            batch.add_column(sa.Column("google_calendar_email", sa.String(255), nullable=True))

    if "school_settings" in insp.get_table_names():
        ss_cols = {c["name"] for c in insp.get_columns("school_settings")}
        if "calendar_admin_email" not in ss_cols:
            with op.batch_alter_table("school_settings") as batch:
                batch.add_column(
                    sa.Column("calendar_admin_email", sa.String(255), nullable=False, server_default="")
                )

    if "course_aliases" not in insp.get_table_names():
        op.create_table(
            "course_aliases",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("alias_key", sa.String(255), nullable=False),
            sa.Column("raw_title", sa.String(255), nullable=False, server_default=""),
            sa.Column("external_series_id", sa.String(255), nullable=True),
            sa.Column("is_ignored", sa.Boolean(), nullable=False, server_default=sa.text("0")),
            sa.Column("course_name", sa.String(255), nullable=False, server_default=""),
            sa.Column("lms_course_id", sa.String(64), nullable=False, server_default=""),
            sa.Column("thumbnail_id", sa.Integer(), sa.ForeignKey("thumbnails.id", ondelete="SET NULL"), nullable=True),
            sa.Column("color", sa.String(32), nullable=False, server_default="#3b82f6"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "alias_key", name="uq_user_alias_key"),
        )
        op.create_index("ix_course_aliases_id", "course_aliases", ["id"])
        op.create_index("ix_course_aliases_user_id", "course_aliases", ["user_id"])
        op.create_index("ix_course_aliases_alias_key", "course_aliases", ["alias_key"])
        op.create_index("ix_course_aliases_external_series_id", "course_aliases", ["external_series_id"])


def downgrade() -> None:
    op.drop_index("ix_course_aliases_external_series_id", table_name="course_aliases")
    op.drop_index("ix_course_aliases_alias_key", table_name="course_aliases")
    op.drop_index("ix_course_aliases_user_id", table_name="course_aliases")
    op.drop_index("ix_course_aliases_id", table_name="course_aliases")
    op.drop_table("course_aliases")

    with op.batch_alter_table("school_settings") as batch:
        batch.drop_column("calendar_admin_email")

    with op.batch_alter_table("users") as batch:
        batch.drop_column("google_calendar_email")
        batch.drop_column("google_calendar_name")
        batch.drop_column("google_calendar_id")
