"""The client/vendor boundary, proved rather than described (LLD D3, D6, D29)."""

import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from sqlalchemy.engine import make_url


def _connect(url: str) -> None:
    plain = make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(plain, connect_timeout=3):
        pass


def _with_database(url: str, database: str) -> str:
    return make_url(url).set(database=database).render_as_string(hide_password=False)


def test_each_app_role_can_connect_to_its_own_database(test_databases):
    _connect(test_databases.loan_app)
    _connect(test_databases.eval_app)


def test_loan_app_role_cannot_connect_to_the_eval_database(test_databases):
    eval_db = make_url(test_databases.eval_app).database
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        _connect(_with_database(test_databases.loan_app, eval_db))


def test_eval_app_role_cannot_connect_to_the_loan_database(test_databases):
    loan_db = make_url(test_databases.loan_app).database
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        _connect(_with_database(test_databases.eval_app, loan_db))


def test_import_contracts_hold():
    result = subprocess.run(
        [str(Path(sys.executable).parent / "lint-imports"), "--no-cache"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
