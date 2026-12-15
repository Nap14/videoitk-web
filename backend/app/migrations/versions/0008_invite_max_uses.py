"""Invites for several people: how many may register with a link and how many already have.

Revision ID: 0008_invite_max_uses
Revises: 0007_user_features
Create Date: 2026-12-15
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_invite_max_uses"
down_revision = "0007_user_features"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("invites")}
    with op.batch_alter_table("invites") as batch:
        if "max_uses" not in existing:
            batch.add_column(sa.Column("max_uses", sa.Integer(), nullable=False, server_default="1"))
        if "used_count" not in existing:
            batch.add_column(sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"))
    # every invite so far was single-use: a used one must stay used
    op.execute("UPDATE invites SET used_count = 1 WHERE used_at IS NOT NULL AND used_count = 0")


def downgrade() -> None:
    with op.batch_alter_table("invites") as batch:
        batch.drop_column("used_count")
        batch.drop_column("max_uses")
