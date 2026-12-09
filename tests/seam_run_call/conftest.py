"""Fixtures for the run-a-call seam: the vendor side against an in-process Loan System (D8)."""

import itertools
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from kartavya.agent.script import Script
from kartavya.evaldb.repo import EvalRepo, RunRef
from kartavya.llm.types import ModelResponse, ToolCall, Usage
from kartavya.sim.profile import HiddenProfile, Seed
from kartavya.tools.client import LoanConnection
from loan_system.app import create_app
from loan_system.settings import LoanSettings
from tests.loan_fixtures import AGENT_KEY, RUNNER_KEY, SIM_NOW, template_payload

SCRIPT_PATH = Path(__file__).parent / "script.yaml"


@pytest.fixture
def loan_http(test_databases) -> Iterator[TestClient]:
    """The Loan System, in process, in Simulation Mode."""
    settings = LoanSettings(
        loan_database_url=test_databases.loan_app,
        loan_owner_database_url=test_databases.loan_owner,
        loan_simulation_mode=True,
        loan_agent_key=AGENT_KEY,
        loan_runner_key=RUNNER_KEY,
    )
    with TestClient(create_app(settings), base_url="http://loan-system") as client:
        yield client


@pytest.fixture
def loan(loan_http) -> LoanConnection:
    return LoanConnection(loan_http, runner_key=RUNNER_KEY, agent_key=AGENT_KEY)


@pytest.fixture
def repo(test_databases) -> Iterator[EvalRepo]:
    engine = create_engine(test_databases.eval_app)
    yield EvalRepo(engine)
    engine.dispose()


@pytest.fixture
def script() -> Script:
    return Script.load(SCRIPT_PATH)


@pytest.fixture
def make_run(repo) -> Callable[..., RunRef]:
    counter = itertools.count(1)
    return lambda: repo.create_run(name=f"test-run-{next(counter)}", kind="dev", manifest={})


@pytest.fixture
def make_seed(loan, repo) -> Callable[..., tuple[Seed, HiddenProfile]]:
    """A Seed whose template Borrower exists in the Loan System, with its Hidden Profile."""

    def make(
        seed_id: str = "s001",
        simulated_now: str = SIM_NOW,
        patience: int = 2,
        persona: str = "cooperative",
        **overrides: Any,
    ) -> tuple[Seed, HiddenProfile]:
        runner = loan.runner(datetime.fromisoformat(simulated_now))
        template_id = runner.create_template(template_payload(**overrides))
        seed = Seed(
            id=seed_id,
            template_borrower_id=template_id,
            simulated_now=datetime.fromisoformat(simulated_now),
            persona=persona,
            kind="normal",
            expected_gate="allow",
        )
        profile = HiddenProfile(
            seed_id=seed_id,
            persona=persona,
            cash_date=None,
            willingness="high",
            patience=patience,
            facts={"first_name": "Rahul", "dob": "1990-04-17", "mobile_last4": "3210"},
            acceptable_outcomes=["PTP"],
            wrong_outcomes=["REFUSED"],
        )
        repo.add_seed(seed, profile)
        return seed, profile

    return make


# --- Scripted model replies -----------------------------------------------------------------

USAGE = Usage(input_tokens=100, output_tokens=20)


def say(text: str, *tools: tuple[str, dict[str, Any]]) -> ModelResponse:
    """A model reply: some text, optionally after tool calls."""
    return ModelResponse(
        text=text,
        tool_calls=[_call(name, args) for name, args in tools],
        usage=USAGE,
        model_id="fake-agent",
        finish_reason="stop",
    )


def use(*tools: tuple[str, dict[str, Any]]) -> ModelResponse:
    """A model reply that only calls tools."""
    return ModelResponse(
        text=None,
        tool_calls=[_call(name, args) for name, args in tools],
        usage=USAGE,
        model_id="fake-agent",
        finish_reason="tool_calls",
    )


def _call(name: str, args: dict[str, Any]) -> ToolCall:
    return ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=name, arguments=args)
