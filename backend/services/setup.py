"""Bring the database up to date on start-up by running the Alembic migrations in migrations/."""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from database import engine

logger = logging.getLogger(__name__)
BACKEND = Path(__file__).resolve().parent.parent


def alembic_config() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    return config


def init_db() -> None:
    config = alembic_config()
    existing = set(inspect(engine).get_table_names())
    if "alembic_version" not in existing and "users" in existing:
        # Made by an earlier version, before migrations: it matches the first migration.
        _add_missing_columns()
        command.stamp(config, "0001")
        logger.info("Existing database marked as migration 0001")
    command.upgrade(config, "head")


def _add_missing_columns() -> None:
    """Columns added to the first schema before there were migrations."""
    columns = {column["name"] for column in inspect(engine).get_columns("products")}
    if "image_version" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE products ADD COLUMN image_version INTEGER"))
