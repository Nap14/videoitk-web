"""
Admin CLI (run from the backend/ folder, or inside the Docker container):

  python -m app.cli create-user --email t@school.ua --name "Ім'я Прізвище" [--role teacher|admin|superadmin]
  python -m app.cli set-role --email t@school.ua --role admin
  python -m app.cli reset-password --email t@school.ua
  python -m app.cli create-invite [--email t@school.ua] [--days 7] [--base-url https://video.school.ua]
  python -m app.cli list-users
  python -m app.cli copy-from-sqlite --source /path/to/videoitk.db   (SQLite -> configured Postgres)

Docker:  docker compose exec backend python -m app.cli create-user --email ... --name ...
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import sys

from app.core.database import SessionLocal, ensure_school_settings_row, run_migrations
from app.core.security import hash_password, validate_password_strength
from app.models.entities import User
from app.services.invite_service import create_invite

ROLES = ("teacher", "admin", "superadmin")


def _ask_password(provided: str | None) -> tuple[str, bool]:
    """Returns (password, generated?)."""
    if provided:
        pw = provided
    elif sys.stdin.isatty():
        pw = getpass.getpass("Пароль (Enter — згенерувати тимчасовий): ")
        if pw:
            if getpass.getpass("Повторіть пароль: ") != pw:
                sys.exit("Паролі не збігаються")
    else:
        pw = ""
    if not pw:
        return secrets.token_urlsafe(9) + "7a", True
    err = validate_password_strength(pw)
    if err:
        sys.exit(err)
    return pw, False


def cmd_create_user(a: argparse.Namespace) -> None:
    email = a.email.strip().lower()
    with SessionLocal() as db:
        if db.query(User).filter(User.email == email).first():
            sys.exit(f"Користувач {email} вже існує")
        pw, generated = _ask_password(a.password)
        db.add(User(email=email, name=a.name.strip(), password_hash=hash_password(pw), role=a.role, timezone=a.timezone))
        db.commit()
    print(f"✅ Створено {a.role}: {email}")
    if generated:
        print(f"   Тимчасовий пароль: {pw}   (попросіть змінити в «Налаштуваннях»)")


def cmd_set_role(a: argparse.Namespace) -> None:
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == a.email.strip().lower()).first()
        if not u:
            sys.exit("Користувача не знайдено")
        u.role = a.role
        db.commit()
    print(f"✅ {a.email}: роль = {a.role}")


def cmd_reset_password(a: argparse.Namespace) -> None:
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == a.email.strip().lower()).first()
        if not u:
            sys.exit("Користувача не знайдено")
        pw, generated = _ask_password(a.password)
        u.password_hash = hash_password(pw)
        db.commit()
    print(f"✅ Пароль для {a.email} змінено")
    if generated:
        print(f"   Тимчасовий пароль: {pw}")


def cmd_create_invite(a: argparse.Namespace) -> None:
    with SessionLocal() as db:
        creator = db.query(User).filter(User.role == "superadmin").first()
        if not creator:
            sys.exit("Спочатку створіть суперадміна: python -m app.cli create-user --role superadmin ...")
        inv, raw = create_invite(db, creator, email=a.email, expires_in_days=a.days)
    base = (a.base_url or "http://localhost:5173").rstrip("/")
    print(f"✅ Запрошення (дійсне до {inv.expires_at:%d.%m.%Y %H:%M} UTC):\n   {base}/?invite={raw}")


def cmd_list_users(_: argparse.Namespace) -> None:
    with SessionLocal() as db:
        for u in db.query(User).order_by(User.id).all():
            print(f"{u.id:>4}  {u.role:<10}  {u.email:<40}  {u.name}")


def cmd_copy_from_sqlite(a: argparse.Namespace) -> None:
    """Copies every row from an existing SQLite database into the configured (empty) database,
    e.g. when moving from SQLite to PostgreSQL. Both must be at the same migration revision."""
    from pathlib import Path

    from sqlalchemy import create_engine, func, inspect, select, text

    from app.core.config import settings
    from app.core.database import engine as target
    from app.models.entities import Base

    src_path = Path(a.source).expanduser().resolve()
    if not src_path.is_file():
        sys.exit(f"Файл не знайдено: {src_path}")
    if settings.is_sqlite:
        sys.exit("Ціль — теж SQLite. Задайте DATABASE_URL (PostgreSQL) у .env і запустіть знову.")
    # Work on a snapshot (the live file stays untouched as a fallback) and bring it to the same
    # migration revision as the code, so a server DB that was never restarted on new code still copies.
    import sqlite3
    import tempfile

    from alembic import command

    from app.core.database import _alembic_config

    snap = Path(tempfile.mkdtemp(prefix="videoitk-copy-")) / "snapshot.db"
    with sqlite3.connect(src_path, timeout=30) as live, sqlite3.connect(snap) as dst_file:
        live.backup(dst_file)
    snap_url = f"sqlite:///{snap}"
    cfg = _alembic_config()
    cfg.set_main_option("sqlalchemy.url", snap_url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    source = create_engine(snap_url)

    def revision(eng) -> str | None:  # type: ignore[no-untyped-def]
        if "alembic_version" not in inspect(eng).get_table_names():
            return None
        with eng.connect() as c:
            return c.execute(text("SELECT version_num FROM alembic_version")).scalar()

    src_rev, dst_rev = revision(source), revision(target)
    if src_rev != dst_rev:
        sys.exit(
            f"Різні версії схеми: SQLite={src_rev}, ціль={dst_rev}. "
            "Спершу запустіть застосунок локально на новому коді (він оновить SQLite), потім повторіть."
        )

    tables = Base.metadata.sorted_tables  # parents before children (FK order)
    with target.connect() as c:
        filled = [t.name for t in tables if c.execute(select(func.count()).select_from(t)).scalar()]
    # a new database already has the starting guides from the migration: replaced by the source's, not a reason to stop
    busy = [name for name in filled if name != "error_guides"]
    if busy and not a.replace:
        sys.exit(
            f"Цільова база не порожня (таблиці: {', '.join(busy)}). Копіювати можна лише в порожню, "
            "або з --replace (стерти її вміст і залити заново)."
        )
    if busy:
        print(f"  --replace: стираю вміст цільової бази ({', '.join(busy)})")

    from datetime import timezone as _tz

    from sqlalchemy import DateTime, String

    from app.models.entities import fit_to_column

    def adapt(t, row: dict) -> dict:  # type: ignore[no-untyped-def]
        out = {}
        for k, v in row.items():
            col = t.c[k]
            if isinstance(col.type, String):
                cut = fit_to_column(v, col)
                if cut is not v:
                    print(f"  ! {t.name}.{k} (id={row.get('id')}): обрізано {len(v)} → {col.type.length} символів")
                v = cut
            elif isinstance(col.type, DateTime) and col.type.timezone and v is not None and v.tzinfo is None:
                v = v.replace(tzinfo=_tz.utc)  # SQLite keeps UTC without the offset
            out[k] = v
        return out

    with source.connect() as src, target.begin() as dst:
        if filled:  # same transaction: if the copy fails, the old content stays
            names = ", ".join(t.name for t in tables)
            if target.dialect.name == "postgresql":
                dst.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
            else:
                for t in reversed(tables):
                    dst.execute(t.delete())
        for t in tables:
            rows = [adapt(t, dict(r._mapping)) for r in src.execute(select(t))]
            if rows:
                dst.execute(t.insert(), rows)
            print(f"  {t.name:<18} {len(rows)}")
        # Postgres sequences must continue after the copied ids
        if target.dialect.name == "postgresql":
            for t in tables:
                if "id" in t.c:
                    dst.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "  # noqa: S608 (table names from our own metadata, no user input)
                        f"COALESCE((SELECT MAX(id) FROM {t.name}), 1), "
                        f"(SELECT MAX(id) FROM {t.name}) IS NOT NULL)"
                    ))
    ensure_school_settings_row()
    print("✅ Дані скопійовано")


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.cli", description="VideoITK admin CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create-user")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--role", choices=ROLES, default="teacher")
    c.add_argument("--timezone", default="Europe/Kyiv")
    c.add_argument("--password", help="Не рекомендовано (залишиться в історії shell). Без нього — запит або генерація.")
    c.set_defaults(fn=cmd_create_user)

    r = sub.add_parser("set-role")
    r.add_argument("--email", required=True)
    r.add_argument("--role", choices=ROLES, required=True)
    r.set_defaults(fn=cmd_set_role)

    rp = sub.add_parser("reset-password")
    rp.add_argument("--email", required=True)
    rp.add_argument("--password")
    rp.set_defaults(fn=cmd_reset_password)

    i = sub.add_parser("create-invite")
    i.add_argument("--email")
    i.add_argument("--days", type=int)
    i.add_argument("--base-url", help="Адреса сайту, напр. https://video.school.ua")
    i.set_defaults(fn=cmd_create_invite)

    sub.add_parser("list-users").set_defaults(fn=cmd_list_users)

    cp = sub.add_parser("copy-from-sqlite", help="Скопіювати всі дані з SQLite у налаштовану (порожню) базу")
    cp.add_argument("--source", required=True, help="Шлях до videoitk.db")
    cp.add_argument("--replace", action="store_true", help="Стерти вміст непорожньої цільової бази і залити заново")
    cp.set_defaults(fn=cmd_copy_from_sqlite)

    args = p.parse_args()
    run_migrations(seed=args.cmd != "copy-from-sqlite")
    args.fn(args)


if __name__ == "__main__":
    main()
