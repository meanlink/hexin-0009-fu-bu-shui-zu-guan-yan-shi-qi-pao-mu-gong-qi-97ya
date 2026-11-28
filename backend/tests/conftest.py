import os
import sys
from pathlib import Path

os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_NAME", "swap_test")
os.environ.setdefault("DB_USER", "app")
os.environ.setdefault("DB_PASSWORD", "x")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402
import pytest  # noqa: E402


def admin_conn():
    from infra.config import DB_HOST, DB_PASSWORD, DB_USER
    return psycopg.connect(host=DB_HOST, user=DB_USER, password=DB_PASSWORD,
                           dbname="postgres", autocommit=True)


@pytest.fixture(scope="session", autouse=True)
def database():
    from infra.config import DB_NAME
    with admin_conn() as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,)).fetchone():
            conn.execute(f'CREATE DATABASE "{DB_NAME}"')
    from infra.bootstrap import migrate
    migrate()
    yield
    with admin_conn() as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{DB_NAME}" WITH (FORCE)')


@pytest.fixture()
def baseline():
    from airlock.demo import seed
    from airlock.forecasting import calculate
    from infra.db import tx
    with tx() as db:
        for table in ("dispatched_hours", "usage_log", "dispatches",
                      "flow_forecast", "flow_fits", "pressure_log", "air_circuits"):
            db.execute(f"DELETE FROM {table}")
        db.execute("UPDATE feed_control SET revision = 0 WHERE id = 1")
        seed(db)
    calculate({"revision": 120})
    return 120
