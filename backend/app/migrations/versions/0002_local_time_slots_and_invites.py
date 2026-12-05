"""Store schedule slots as wall-clock time in the school timezone; add invites.

UTC storage shifted lessons by an hour after every DST change. Existing UTC values are converted
to the school timezone using *today's* offset (correct for slots created in the current DST period).

Revision ID: 0002_local_time_slots
Revises: 0001_baseline
Create Date: 2026-12-05
"""
from __future__ import annotations

import os
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from alembic import op

revision = "0002_local_time_slots"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _as_time(raw) -> time:  # type: ignore[no-untyped-def]
    if isinstance(raw, time):
        return raw
    parts = str(raw or "12:00").strip().split(":")
    return time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)


def _convert(day: str, t: time, from_tz: ZoneInfo, to_tz: ZoneInfo) -> tuple[str, time]:
    if day not in DAYS:
        day = "Monday"
    now = datetime.now(from_tz)
    monday = (now - timedelta(days=now.weekday())).date()
    d = monday + timedelta(days=DAYS.index(day))
    dt = datetime(d.year, d.month, d.day, t.hour, t.minute, tzinfo=from_tz).astimezone(to_tz)
    return dt.strftime("%A"), time(dt.hour, dt.minute)


def _bind_time(conn, t: time):  # type: ignore[no-untyped-def]
    # SQLAlchemy stores TIME in SQLite as text 'HH:MM:SS.ffffff'; raw sqlite3 can't bind time objects
    if conn.dialect.name == "sqlite":
        return f"{t.hour:02d}:{t.minute:02d}:00.000000"
    return t


def upgrade() -> None:
    school_tz_name = os.getenv("SCHOOL_TIMEZONE", "Europe/Kyiv")
    school_tz = ZoneInfo(school_tz_name)

    # The table may already exist if an older dev server ran `create_all` with the new models
    # before this migration (seen locally): create it only when missing.
    insp = sa.inspect(op.get_bind())
    if "invites" not in insp.get_table_names():
        op.create_table(
            "invites",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("token_hash", sa.String(64), nullable=False),
            sa.Column("email", sa.String(255), nullable=True),
            sa.Column("role", sa.String(32), nullable=False, server_default="teacher"),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("used_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_invites_id", "invites", ["id"])
        op.create_index("ix_invites_token_hash", "invites", ["token_hash"], unique=True)
    else:
        existing_idx = {i["name"] for i in insp.get_indexes("invites")}
        if "ix_invites_id" not in existing_idx:
            op.create_index("ix_invites_id", "invites", ["id"])
        if "ix_invites_token_hash" not in existing_idx:
            op.create_index("ix_invites_token_hash", "invites", ["token_hash"], unique=True)

    with op.batch_alter_table("schedule_slots") as batch:
        batch.add_column(sa.Column("day_of_week", sa.String(16), nullable=True))
        batch.add_column(sa.Column("start_time", sa.Time(), nullable=True))
        batch.add_column(sa.Column("timezone", sa.String(64), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, day_of_week_utc, start_time_utc FROM schedule_slots")).all()
    utc = ZoneInfo("UTC")
    for sid, day_utc, t_utc in rows:
        day_local, t_local = _convert(day_utc, _as_time(t_utc), utc, school_tz)
        conn.execute(
            sa.text("UPDATE schedule_slots SET day_of_week = :d, start_time = :t, timezone = :tz WHERE id = :id"),
            {"d": day_local, "t": _bind_time(conn, t_local), "tz": school_tz_name, "id": sid},
        )

    with op.batch_alter_table("schedule_slots") as batch:
        batch.drop_constraint("uq_user_day_time_utc", type_="unique")
        batch.drop_column("day_of_week_utc")
        batch.drop_column("start_time_utc")
        batch.drop_column("source_timezone")
        batch.alter_column("day_of_week", existing_type=sa.String(16), nullable=False)
        batch.alter_column("start_time", existing_type=sa.Time(), nullable=False)
        batch.alter_column(
            "timezone", existing_type=sa.String(64), nullable=False, server_default="Europe/Kyiv"
        )
        batch.create_unique_constraint("uq_user_day_time", ["user_id", "day_of_week", "start_time"])


def downgrade() -> None:
    with op.batch_alter_table("schedule_slots") as batch:
        batch.add_column(sa.Column("day_of_week_utc", sa.String(16), nullable=True))
        batch.add_column(sa.Column("start_time_utc", sa.Time(), nullable=True))
        batch.add_column(sa.Column("source_timezone", sa.String(64), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, day_of_week, start_time, timezone FROM schedule_slots")).all()
    utc = ZoneInfo("UTC")
    for sid, day, t, tz_name in rows:
        day_utc, t_utc = _convert(day, _as_time(t), ZoneInfo(tz_name or "Europe/Kyiv"), utc)
        conn.execute(
            sa.text(
                "UPDATE schedule_slots SET day_of_week_utc = :d, start_time_utc = :t, source_timezone = :tz "
                "WHERE id = :id"
            ),
            {"d": day_utc, "t": _bind_time(conn, t_utc), "tz": tz_name, "id": sid},
        )

    with op.batch_alter_table("schedule_slots") as batch:
        batch.drop_constraint("uq_user_day_time", type_="unique")
        batch.drop_column("day_of_week")
        batch.drop_column("start_time")
        batch.drop_column("timezone")
        batch.alter_column("day_of_week_utc", existing_type=sa.String(16), nullable=False)
        batch.alter_column("start_time_utc", existing_type=sa.Time(), nullable=False)
        batch.alter_column("source_timezone", existing_type=sa.String(64), nullable=False)
        batch.create_unique_constraint("uq_user_day_time_utc", ["user_id", "day_of_week_utc", "start_time_utc"])

    op.drop_index("ix_invites_token_hash", table_name="invites")
    op.drop_index("ix_invites_id", table_name="invites")
    op.drop_table("invites")
