"""Test-wide fixtures: real Postgres test databases, migrated once, truncated per test.

Tests never skip when Postgres is down: they fail with a message saying how to start it.
"""

from collections.abc import Iterator

import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from kartavya.evaldb.migrate import upgrade as upgrade_eval
from kartavya.settings import VendorSettings
from loan_system.db.migrate import upgrade as upgrade_loan
from loan_system.settings import LoanSettings


def to_test_url(url: str) -> str:
    """The test database is the configured database with a `_test` suffix."""
    parsed = make_url(url)
    return parsed.set(database=f"{parsed.database}_test").render_as_string(hide_password=False)


def _psycopg_url(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def _require_postgres(url: str) -> None:
    try:
        with psycopg.connect(_psycopg_url(url), connect_timeout=3):
            pass
    except psycopg.OperationalError as exc:
        pytest.fail(
            f"Postgres test database unreachable ({make_url(url).database}). "
            f"Start it with `docker compose up -d`.\n{exc}",
            pytrace=False,
        )


class TestDatabases:
    def __init__(self, loan: LoanSettings, vendor: VendorSettings) -> None:
        self.loan_app = to_test_url(loan.loan_database_url)
        self.loan_owner = to_test_url(loan.loan_owner_database_url)
        self.eval_app = to_test_url(vendor.eval_database_url)
        self.eval_owner = to_test_url(vendor.eval_owner_database_url)


@pytest.fixture(scope="session")
def test_databases() -> TestDatabases:
    # Only the database URLs are read here; the API keys are set per client in the seam fixtures.
    placeholder_key = "unused-placeholder-key"
    loan = LoanSettings(loan_agent_key=placeholder_key, loan_runner_key=placeholder_key)
    dbs = TestDatabases(loan, VendorSettings())
    for url in (dbs.loan_owner, dbs.eval_owner):
        _require_postgres(url)
    upgrade_loan(dbs.loan_owner)
    upgrade_eval(dbs.eval_owner)
    return dbs


def _truncate_all(owner_url: str) -> None:
    engine = create_engine(owner_url)
    try:
        with engine.begin() as conn:
            tables = (
                conn.execute(
                    text(
                        "SELECT quote_ident(tablename) FROM pg_tables "
                        "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                    )
                )
                .scalars()
                .all()
            )
            if tables:
                conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def clean_databases(test_databases: TestDatabases) -> Iterator[None]:
    _truncate_all(test_databases.loan_owner)
    _truncate_all(test_databases.eval_owner)
    yield
