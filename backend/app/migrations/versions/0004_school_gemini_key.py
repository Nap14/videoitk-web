"""Store the school-wide Gemini API key encrypted in school_settings (set by admins in the UI).

Revision ID: 0004_school_gemini_key
Revises: 0003_gcal_and_aliases
Create Date: 2026-12-09
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_school_gemini_key"
down_revision = "0003_gcal_and_aliases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "school_settings" not in insp.get_table_names():
        return
    if "gemini_api_key_encrypted" not in {c["name"] for c in insp.get_columns("school_settings")}:
        with op.batch_alter_table("school_settings") as batch:
            batch.add_column(sa.Column("gemini_api_key_encrypted", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("school_settings") as batch:
        batch.drop_column("gemini_api_key_encrypted")
