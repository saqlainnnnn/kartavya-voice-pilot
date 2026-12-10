"""The persona-fidelity check (LLD §9.7, D59): card plus Borrower lines, the Judge's failure rules."""

import json

import pytest
from typer.testing import CliRunner

from kartavya.llm.config import ModelsConfig
from kartavya.llm.errors import QuotaExhausted
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import ModelResponse, Params, Usage
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
from kartavya.sim.personas import PERSONAS
from kartavya.simcheck.persona_check import PROMPT, PROMPT_HASH, check_run
from kartavya_demo.cli import app
from tests.seam_run_call.conftest import say

GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))
PASS = json.dumps({"reason": "Friendly throughout.", "verdict": "pass"})
PARAMS = Params(max_tokens=512)


def reply(text: str = PASS, model_id: str = "checker") -> ModelResponse:
    return ModelResponse(
        text=text, usage=Usage(input_tokens=30), model_id=model_id, finish_reason="stop"
    )


@pytest.fixture
def run_id(make_seed, make_run, script, loan, repo):
    seeds = [make_seed(seed_id="s001")[0], make_seed(seed_id="s002", persona="angry")[0]]
    run_ref = make_run()
    execute_run(
        run_ref,
        [(seed.id, script.version) for seed in seeds],
        [script],
        repo=repo,
        loan=loan,
        agent=ScriptedFakeProvider(lambda messages: GOODBYE),
        params=Params(max_tokens=512),
        borrower_for=lambda seed, profile: ScriptedBorrower([]),
    )
    return run_ref.id


def check(repo, run_id, provider):
    return check_run(run_id, repo=repo, provider=provider, model_id="checker", params=PARAMS)


def test_each_call_is_checked_once_against_its_own_persona_card(repo, run_id):
    provider = ScriptedFakeProvider(lambda m: reply())
    first = check(repo, run_id, provider)
    again = check(repo, run_id, ScriptedFakeProvider(lambda m: reply()))

    assert (first.checked, again.checked, again.skipped) == (2, 0, 2)
    system, user = provider.requests[0]
    assert system.content == PROMPT
    assert PERSONAS["cooperative"].card in user.content and "Goodbye." not in user.content
    assert PERSONAS["angry"].card in provider.requests[1][1].content
    assert set(repo.persona_checks("checker", PROMPT_HASH).values()) == {"pass"}


def test_an_invalid_reply_gets_one_repair_then_nothing_is_stored(repo, run_id):
    replies = iter([reply("nope"), reply(), reply("nope"), reply("still nope")])

    summary = check(repo, run_id, ScriptedFakeProvider(lambda m: next(replies)))

    assert (summary.checked, len(summary.failed)) == (1, 1)
    assert len(repo.persona_checks("checker", PROMPT_HASH)) == 1


def test_quota_stops_and_another_model_stores_nothing(repo, run_id):
    def out_of_quota(messages):
        raise QuotaExhausted("daily limit")

    stopped = check(repo, run_id, ScriptedFakeProvider(out_of_quota))
    drifted = check(repo, run_id, ScriptedFakeProvider(lambda m: reply(model_id="other")))

    assert stopped.stopped == "quota" and drifted.stopped == "model_changed"
    assert repo.persona_checks("checker", PROMPT_HASH) == {}


def test_the_command_checks_a_run_and_says_what_it_did(repo, run_id, test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    model_id = ModelsConfig.load().persona_check.model_id
    fake = ScriptedFakeProvider(lambda m: reply(model_id=model_id))
    monkeypatch.setattr("kartavya.cli.role_provider", lambda *args: fake)

    result = CliRunner().invoke(app, ["persona-check", "--run", str(run_id)])

    assert result.exit_code == 0, result.output
    assert "Checked 2 calls; 0 skipped" in result.output


def test_the_sim_report_reads_the_runs_checks(repo, run_id, test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    model_id = ModelsConfig.load().persona_check.model_id
    check_run(
        run_id,
        repo=repo,
        provider=ScriptedFakeProvider(lambda m: reply(model_id=model_id)),
        model_id=model_id,
        params=PARAMS,
    )

    result = CliRunner().invoke(app, ["report", "sim", "--run", str(run_id)])

    assert result.exit_code == 0, result.output
    assert "| cooperative | 1/1 = 1.00" in result.output and "| angry | 1/1" in result.output
