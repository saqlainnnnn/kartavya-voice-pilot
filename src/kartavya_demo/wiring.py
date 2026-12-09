"""Seeding the demo and playing its Call against an in-process Loan System."""

import secrets
import uuid
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.exc import NoResultFound

from kartavya.agent.guard import GroundingMode
from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord, EvalRepo
from kartavya.graders.stored import grade_stored
from kartavya.llm.types import Params
from kartavya.runner.call import run_call
from kartavya.settings import VendorSettings
from kartavya.tools.client import LoanConnection
from kartavya_demo import conversation
from loan_system.app import create_app
from loan_system.settings import LoanDatabaseSettings, LoanSettings

with warnings.catch_warnings():  # Starlette nags about httpx; the client works as is.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")
    from fastapi.testclient import TestClient

LOG_PATH = Path("logs/loan-system.jsonl")

PARAMS = Params(max_tokens=512)


@contextmanager
def in_process_loan_system() -> Iterator[LoanConnection]:
    """The Loan System in Simulation Mode, served in this process.

    The API keys are made up per process: they only ever pass between this process's client
    and server, so the demo needs none configured. Its JSON logs go to `LOG_PATH`, keeping
    the terminal for the Call.
    """
    agent_key, runner_key = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    databases = LoanDatabaseSettings()
    settings = LoanSettings(
        loan_database_url=databases.loan_database_url,
        loan_owner_database_url=databases.loan_owner_database_url,
        loan_simulation_mode=True,
        loan_agent_key=agent_key,
        loan_runner_key=runner_key,
    )
    LOG_PATH.parent.mkdir(exist_ok=True)
    with (
        LOG_PATH.open("a", encoding="utf-8") as log,
        TestClient(create_app(settings, log_stream=log), base_url="http://loan-system") as http,
    ):
        yield LoanConnection(http, runner_key=runner_key, agent_key=agent_key)


@contextmanager
def eval_repo() -> Iterator[EvalRepo]:
    engine = create_engine(VendorSettings().eval_database_url)
    try:
        yield EvalRepo(engine)
    finally:
        engine.dispose()


class Seeding(StrEnum):
    CREATED = "Seeded demo."
    EXISTS = "Seed demo already seeded."
    RESTORED = "Re-created the demo template (the loan database had lost it)."


def seed_demo(loan: LoanConnection, repo: EvalRepo) -> Seeding:
    """Create the demo template Borrower and Seed if missing.

    The Seed lives in the eval database and its template in the loan database, so either can
    be reset alone: a Seed whose template is gone gets a new template.
    """
    runner = loan.runner(conversation.SIMULATED_NOW)
    try:
        seed, _ = repo.load_seed(conversation.SEED_ID)
    except NoResultFound:
        template_id = runner.create_template(conversation.TEMPLATE)
        repo.add_seed(conversation.seed(template_id), conversation.PROFILE)
        return Seeding.CREATED
    if runner.borrower_exists(seed.template_borrower_id):
        return Seeding.EXISTS
    repo.set_seed_template(seed.id, runner.create_template(conversation.TEMPLATE))
    return Seeding.RESTORED


def play_demo(
    loan: LoanConnection, repo: EvalRepo, script_path: Path, mode: GroundingMode
) -> CallRecord:
    """Play the scripted demo Call into a fresh dev Run, then grade it."""
    script = Script.load(script_path)
    seed, profile = repo.load_seed(conversation.SEED_ID)
    run = repo.create_run(
        name=f"demo-{uuid.uuid4().hex[:8]}",
        kind="dev",
        manifest={
            "script_version": script.version,
            "script_hash": script.content_hash,
            "agent_model": conversation.MODEL_ID,
            "grounding_mode": mode,
            "seeds": [seed.id],
        },
    )
    record = run_call(
        seed, profile, script, conversation.agent(), conversation.borrower(), loan, repo,
        run=run, params=PARAMS, grounding_mode=mode,
    )  # fmt: skip
    grade_stored(repo, script_path.parent, run_id=run.id)
    return record
