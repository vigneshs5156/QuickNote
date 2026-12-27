"""Server-side tasks that must not be possible from the web.

    python manage.py create-admin USERNAME [--name "Full Name"]   add a platform admin (asks for the password)
    python manage.py reset-admin USERNAME                         set a new password for an admin
    python manage.py disable-admin USERNAME                       stop an admin signing in
    python manage.py list-admins

In Docker: docker compose exec app python manage.py create-admin you
"""

import argparse
import getpass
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
            db.add(PlatformAdmin(username=username, full_name=args.name or username, password_hash=hash_password(_ask_password())))
            print(f"Admin {username} created. Sign in at /#/admin.")
        elif args.command == "reset-admin":
            admin = _find(db, args.username)
            admin.password_hash, admin.active = hash_password(_ask_password()), True
            db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
            print(f"New password set for {admin.username}; signed out everywhere.")
        elif args.command == "disable-admin":
            admin = _find(db, args.username)
            admin.active = False
            db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
            print(f"{admin.username} can no longer sign in.")
        else:
            for admin in db.scalars(select(PlatformAdmin).order_by(PlatformAdmin.username)):
                print(f"{admin.username:20} {admin.full_name:30} {'active' if admin.active else 'disabled'}")
        db.commit()


if __name__ == "__main__":
    main()
