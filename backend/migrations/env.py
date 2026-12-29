"""Alembic environment. Migrations run on start-up (services/setup.py) or with `alembic upgrade head`.

All pending migrations run in one transaction: if any step fails, the database is left exactly as it was.
"""

from alembic import context
from sqlalchemy import create_engine, event, text

import tables  # noqa: F401  (registers the tables)
from database import DATABASE_URL, IS_SQLITE, Base, engine


def _sqlite_engine():
    """Python's sqlite3 commits each CREATE and ALTER on its own, so a migration that failed halfway would stay
    half done. This engine hands transactions to SQLite itself, which can roll schema changes back."""
    migration_engine = create_engine(DATABASE_URL, connect_args={"timeout": 15})

    @event.listens_for(migration_engine, "connect")
    def _connect(dbapi_connection, _record):
        dbapi_connection.isolation_level = None  # no implicit transactions or commits from the driver
        # SQLite changes a table by copying it. With foreign keys on, dropping the old copy of bills would
        # cascade-delete every bill line, so they stay off while migrating (checked again before committing).
        dbapi_connection.execute("PRAGMA foreign_keys=OFF")
        dbapi_connection.execute("PRAGMA busy_timeout=15000")

    @event.listens_for(migration_engine, "begin")
    def _begin(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")  # take the write lock now, not halfway through

    return migration_engine


def run_migrations() -> None:
    supplied = context.config.attributes.get("connection")
    if supplied is not None:
        context.configure(connection=supplied, target_metadata=Base.metadata)
        context.run_migrations()
        return
    migration_engine = _sqlite_engine() if IS_SQLITE else engine
    try:
        with migration_engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=IS_SQLITE)
            with connection.begin():
                if not IS_SQLITE:
                    connection.execute(text("SELECT pg_advisory_xact_lock(417062931)"))
                context.run_migrations()
                if IS_SQLITE:
                    problems = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                    if problems:
                        raise RuntimeError(f"Foreign key problems after migrating, nothing was changed: {problems[:5]}")
    finally:
        if migration_engine is not engine:
            migration_engine.dispose()


run_migrations()
