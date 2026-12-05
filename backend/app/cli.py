"""
Admin CLI (run from the backend/ folder, or inside the Docker container):

  python -m app.cli create-user --email t@school.ua --name "Ім'я Прізвище" [--role teacher|admin|superadmin]
  python -m app.cli set-role --email t@school.ua --role admin
  python -m app.cli reset-password --email t@school.ua
  python -m app.cli create-invite [--email t@school.ua] [--days 7] [--base-url https://video.school.ua]
  python -m app.cli list-users

Docker:  docker compose exec backend python -m app.cli create-user --email ... --name ...
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import sys

from app.core.database import SessionLocal, run_migrations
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

    args = p.parse_args()
    run_migrations()
    args.fn(args)


if __name__ == "__main__":
    main()
