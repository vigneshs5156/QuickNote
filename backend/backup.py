"""Back up the QuickNote database.

    python backup.py [folder] [--keep N]

SQLite: copies the live database with SQLite's online backup (safe while billing runs).
PostgreSQL: runs pg_dump (it must be installed) into a custom-format dump.
Keeps the newest N backups in the folder (default 30) and deletes older ones.
Run it daily from cron, for example:
    15 23 * * *  cd /path/to/backend && venv/bin/python backup.py /path/to/backups
"""

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from database import DATABASE_URL, IS_SQLITE  # noqa: E402

PREFIX = "quicknote-"


def backup_sqlite(target: Path) -> None:
    source_path = DATABASE_URL.removeprefix("sqlite:///")
    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()


def backup_postgres(target: Path) -> None:
    if not shutil.which("pg_dump"):
        sys.exit("pg_dump not found: install the PostgreSQL client tools, or use your host's backups.")
    url = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
    subprocess.run(["pg_dump", "--format=custom", "--no-owner", f"--file={target}", url], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up the QuickNote database.")
    parser.add_argument("folder", nargs="?", default="backups", help="where to write backups (default: ./backups)")
    parser.add_argument("--keep", type=int, default=30, help="how many backups to keep (default: 30)")
    args = parser.parse_args()

    folder = Path(args.folder).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = ".sqlite3" if IS_SQLITE else ".dump"
    target = folder / f"{PREFIX}{stamp}{suffix}"

    (backup_sqlite if IS_SQLITE else backup_postgres)(target)
    os.chmod(target, 0o600)  # backups hold customer phone numbers
    print(f"Backed up to {target} ({target.stat().st_size / 1024:.0f} KB)")

    old = sorted(folder.glob(f"{PREFIX}*{suffix}"))[:-args.keep] if args.keep > 0 else []
    for path in old:
        path.unlink()
    if old:
        print(f"Removed {len(old)} older backup(s)")


if __name__ == "__main__":
    main()
