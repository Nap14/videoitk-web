"""Remember which video file an upload came from (size + modification time).

A loose video name without a date ("Blender.mp4") can be reused for next week's recording; the file
size and fingerprint tell the new file from the one already uploaded.

Revision ID: 0005_upload_file_fingerprint
Revises: 0004_school_gemini_key
Create Date: 2026-12-09
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_upload_file_fingerprint"
down_revision = "0004_school_gemini_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "upload_records" not in insp.get_table_names():
        return
    existing = {c["name"] for c in insp.get_columns("upload_records")}
    with op.batch_alter_table("upload_records") as batch:
        if "file_size_bytes" not in existing:
            batch.add_column(sa.Column("file_size_bytes", sa.BigInteger(), nullable=True))
        if "file_fingerprint" not in existing:
            batch.add_column(sa.Column("file_fingerprint", sa.String(64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("upload_records") as batch:
        batch.drop_column("file_fingerprint")
        batch.drop_column("file_size_bytes")
