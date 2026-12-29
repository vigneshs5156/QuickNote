"""Bring the database up to date on start-up by running the Alembic migrations in migrations/."""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from database import IS_SQLITE, engine

logger = logging.getLogger(__name__)
BACKEND = Path(__file__).resolve().parent.parent


def alembic_config() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    return config


def init_db() -> None:
    config = alembic_config()
    if IS_SQLITE:
        _upgrade(config, engine)
    else:
        # A transaction-scoped advisory lock also covers the legacy schema check.
        # Every Cloud Run instance and the Alembic CLI use the same lock.
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(417062931)"))
            config.attributes["connection"] = connection
            _upgrade(config, connection)


def _upgrade(config, bind) -> None:
    existing = set(inspect(bind).get_table_names())
    if "alembic_version" not in existing and "users" in existing:
        # Made by an earlier version, before migrations: it matches the first migration.
        _add_missing_columns(bind)
        command.stamp(config, "0001")
        logger.info("Existing database marked as migration 0001")
    command.upgrade(config, "head")


def _add_missing_columns(bind) -> None:
    """Columns added to the first schema before there were migrations."""
    columns = {column["name"] for column in inspect(bind).get_columns("products")}
    if "image_version" not in columns:
        if IS_SQLITE:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE products ADD COLUMN image_version INTEGER"))
        else:
            bind.execute(text("ALTER TABLE products ADD COLUMN image_version INTEGER"))
