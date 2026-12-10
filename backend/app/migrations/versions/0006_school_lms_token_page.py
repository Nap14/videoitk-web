"""SendPulse page a teacher is sent to for a fresh LMS token (school setting, set by an admin).

Revision ID: 0006_school_lms_token_page
Revises: 0005_upload_file_fingerprint
Create Date: 2026-12-10
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_school_lms_token_page"
down_revision = "0005_upload_file_fingerprint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "school_settings" not in insp.get_table_names():
        return
    if "lms_token_page_url" not in {c["name"] for c in insp.get_columns("school_settings")}:
        with op.batch_alter_table("school_settings") as batch:
            batch.add_column(sa.Column("lms_token_page_url", sa.String(512), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("school_settings") as batch:
        batch.drop_column("lms_token_page_url")
