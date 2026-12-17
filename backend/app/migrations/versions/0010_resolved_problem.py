"""Uploads: the error that the superadmin marked as solved.

Revision ID: 0010_resolved_problem
Revises: 0009_error_guides
Create Date: 2026-12-17
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_resolved_problem"
down_revision = "0009_error_guides"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "resolved_problem" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("upload_records")}:
        return
    with op.batch_alter_table("upload_records") as batch:
        batch.add_column(sa.Column("resolved_problem", sa.String(512), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("upload_records") as batch:
        batch.drop_column("resolved_problem")
