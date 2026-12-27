"""Each test session gets a fresh database: SQLite by default, or TEST_DATABASE_URL (e.g. PostgreSQL)."""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.sqlite3"
os.environ["FRONTEND_DIST"] = _tmp  # don't serve the real build in tests

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import main  # noqa: E402
from database import Base, engine  # noqa: E402


def wipe() -> None:
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))


@pytest.fixture(scope="session")
def client():
    wipe()
    with TestClient(main.app) as test_client:  # start-up runs the migrations
        yield test_client
    wipe()


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    from services import password_reset, security
    for limiter in (security.login_failures_by_address, security.voice_requests, security.data_exports,
                    password_reset.codes_per_account, password_reset.codes_per_address, password_reset.resets_per_address):
        limiter.clear()


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
