"""Server-side tasks that must not be possible from the web.

    python manage.py create-admin USERNAME [--name "Full Name"] [--email you@example.com]
                                                                  add a platform admin (asks for the password)
    python manage.py set-admin-email USERNAME EMAIL               where "Forgot password?" codes go ("" to remove)
    python manage.py reset-admin USERNAME                         set a new password for an admin
    python manage.py disable-admin USERNAME                       stop an admin signing in
    python manage.py list-admins

In Docker: docker compose exec app python manage.py create-admin you
"""

import argparse
import getpass
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")
load_dotenv()

from sqlalchemy import delete, select  # noqa: E402

from database import SessionLocal  # noqa: E402
from services.security import hash_password  # noqa: E402
from services.setup import init_db  # noqa: E402
from tables import AdminSession, PlatformAdmin  # noqa: E402


def _ask_password() -> str:
    while True:
        password = getpass.getpass("Password (at least 12 characters): ")
        if len(password) < 12:
            print("Too short.")
            continue
        if getpass.getpass("Again: ") != password:
            print("The two passwords do not match.")
            continue
        return password


def _check_email(email: str) -> str:
    email = email.strip().lower()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        sys.exit(f"{email} doesn't look like an email address.")
    return email


def _find(db, username: str) -> PlatformAdmin:
    admin = db.scalar(select(PlatformAdmin).where(PlatformAdmin.username == username.lower()))
    if admin is None:
        sys.exit(f"No admin called {username}.")
    return admin


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-admin")
    create.add_argument("username")
    create.add_argument("--name", default="")
    create.add_argument("--email", default="", help="recovery email for password reset codes")
    set_email = commands.add_parser("set-admin-email")
    set_email.add_argument("username")
    set_email.add_argument("email")
    commands.add_parser("reset-admin").add_argument("username")
    commands.add_parser("disable-admin").add_argument("username")
    commands.add_parser("list-admins")
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        if args.command == "create-admin":
            username = args.username.strip().lower()
            if db.scalar(select(PlatformAdmin).where(PlatformAdmin.username == username)):
                sys.exit(f"{username} already exists. Use reset-admin to change the password.")
            email = _check_email(args.email)
            db.add(PlatformAdmin(username=username, full_name=args.name or username, email=email,
                                 password_hash=hash_password(_ask_password())))
            print(f"Admin {username} created. Sign in at /#/admin.")
        elif args.command == "reset-admin":
            admin = _find(db, args.username)
            admin.password_hash, admin.active = hash_password(_ask_password()), True
            db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
            print(f"New password set for {admin.username}; signed out everywhere.")
        elif args.command == "set-admin-email":
            admin = _find(db, args.username)
            admin.email = _check_email(args.email)
            print(f"Reset codes for {admin.username} go to {admin.email}." if admin.email
                  else f"{admin.username} has no recovery email now.")
        elif args.command == "disable-admin":
            admin = _find(db, args.username)
            admin.active = False
            db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
            print(f"{admin.username} can no longer sign in.")
        else:
            for admin in db.scalars(select(PlatformAdmin).order_by(PlatformAdmin.username)):
                print(f"{admin.username:20} {admin.full_name:30} {admin.email or '(no email)':32} "
                      f"{'active' if admin.active else 'disabled'}")
        db.commit()


if __name__ == "__main__":
    main()
