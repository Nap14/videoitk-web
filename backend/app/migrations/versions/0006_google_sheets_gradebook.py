"""Google Sheets gradebook: sheet metadata on users, the sheet tab on schedule slots, ignored lesson dates.

Revision ID: 0006_google_sheets_gradebook
Revises: 0005_upload_file_fingerprint
Create Date: 2026-12-11
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_google_sheets_gradebook"
down_revision = "0005_upload_file_fingerprint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())

    user_cols = {c["name"] for c in insp.get_columns("users")}
    with op.batch_alter_table("users") as batch:
        if "google_sheets_id" not in user_cols:
            batch.add_column(sa.Column("google_sheets_id", sa.String(255), nullable=False, server_default=""))
        if "google_sheets_title" not in user_cols:
            batch.add_column(sa.Column("google_sheets_title", sa.String(255), nullable=True))
        if "google_sheets_email" not in user_cols:
            batch.add_column(sa.Column("google_sheets_email", sa.String(255), nullable=True))

    slot_cols = {c["name"] for c in insp.get_columns("schedule_slots")}
    if "gradebook_sheet_tab" not in slot_cols:
        with op.batch_alter_table("schedule_slots") as batch:
            batch.add_column(sa.Column("gradebook_sheet_tab", sa.String(255), nullable=False, server_default=""))

    if "gradebook_ignored_lessons" not in insp.get_table_names():
        op.create_table(
            "gradebook_ignored_lessons",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sheet_tab", sa.String(255), nullable=False),
            sa.Column("date_label", sa.String(32), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "sheet_tab", "date_label", name="uq_user_tab_ignored_date"),
        )
        op.create_index("ix_gradebook_ignored_lessons_id", "gradebook_ignored_lessons", ["id"])
        op.create_index("ix_gradebook_ignored_lessons_user_id", "gradebook_ignored_lessons", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_gradebook_ignored_lessons_user_id", table_name="gradebook_ignored_lessons")
    op.drop_index("ix_gradebook_ignored_lessons_id", table_name="gradebook_ignored_lessons")
    op.drop_table("gradebook_ignored_lessons")

    with op.batch_alter_table("schedule_slots") as batch:
        batch.drop_column("gradebook_sheet_tab")

    with op.batch_alter_table("users") as batch:
        batch.drop_column("google_sheets_email")
        batch.drop_column("google_sheets_title")
        batch.drop_column("google_sheets_id")
