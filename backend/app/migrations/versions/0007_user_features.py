"""Features the superadmin turned on for an account (a row = the feature is on).

Revision ID: 0007_user_features
Revises: 0006_google_sheets_gradebook
Create Date: 2026-12-12
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_user_features"
down_revision = "0006_google_sheets_gradebook"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "user_features" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "user_features",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("feature", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "feature", name="uq_user_feature"),
    )
    op.create_index("ix_user_features_id", "user_features", ["id"])
    op.create_index("ix_user_features_user_id", "user_features", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_features_user_id", table_name="user_features")
    op.drop_index("ix_user_features_id", table_name="user_features")
    op.drop_table("user_features")
