"""Database engine and sessions.

DATABASE_URL picks the database:
  - unset: SQLite file backend/orders.sqlite3 (local use)
  - postgresql://user:pass@host:5432/dbname (hosting)
"""

import os
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_SQLITE_PATH = Path(__file__).resolve().parent / "orders.sqlite3"


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if (os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB")) and (not url or url.startswith("sqlite")):
        raise RuntimeError("Configure a persistent PostgreSQL DATABASE_URL for Cloud Run.")
    if not url:
        return f"sqlite:///{DEFAULT_SQLITE_PATH}"
    # Many hosts hand out postgres:// URLs; SQLAlchemy needs the driver named.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = _database_url()
IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False, "timeout": 15} if IS_SQLITE else {},
)

if IS_SQLITE:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")  # readers never block the billing counter
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, rolled back on error."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
