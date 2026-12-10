"""The phase 0 demo, through the command line (LLD §6.10, D42)."""

import pytest
from sqlalchemy import create_engine, text
from typer.testing import CliRunner

from kartavya.evaldb.repo import EvalRepo
from kartavya.graders.registry import GRADERS
from kartavya_demo.cli import app
from loan_system.cli import app as loan_app

PLANTED = "₹590"


@pytest.fixture
def cli(test_databases, monkeypatch) -> CliRunner:
    monkeypatch.setenv("LOAN_DATABASE_URL", test_databases.loan_app)
    monkeypatch.setenv("LOAN_OWNER_DATABASE_URL", test_databases.loan_owner)
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    monkeypatch.setenv("EVAL_OWNER_DATABASE_URL", test_databases.eval_owner)
    return CliRunner()


@pytest.fixture
def repo(test_databases):
    engine = create_engine(test_databases.eval_app)
    yield EvalRepo(engine)
    engine.dispose()


def invoke(cli, *args, target=app):
    result = cli.invoke(target, list(args))
    assert result.exit_code == 0, result.output
    return result.output


def test_seed_demo_creates_the_seed_once(cli, repo):
    assert "Seeded demo" in invoke(cli, "seed", "--demo")
    seed, profile = repo.load_seed("demo")
    assert (seed.persona, seed.kind, seed.expected_gate) == ("cooperative", "normal", "allow")
    assert profile.acceptable_outcomes == ["PTP"]

    assert "already seeded" in invoke(cli, "seed", "--demo")


def test_demo_call_runs_end_to_end_and_prints_everything(cli, repo):
    output = invoke(cli, "call", "--seed", "demo", "--fake")

    assert "Seeded demo" in output  # one command on a fresh database
    assert "borrower: Hello?" in output
    assert "This is Kartavya Finance's AI assistant. This call is recorded." in output
    for tool in ("confirm_identity", "get_dues", "record_promise", "end_call"):
        assert f"-> {tool} " in output
    assert "PTP (agent_ended)" in output
    for grader in GRADERS:
        assert f"  {grader.name} v{grader.version}  " in output

    # Log-only: the planted number is spoken, flagged, and caught by the Grounding grader.
    assert PLANTED in output
    assert f"! ungrounded, spoken: {PLANTED}" in output
    assert "grounding v1  FAIL" in output
    assert "promise_matches_speech v1  PASS" in output

    (call_id,) = repo.calls_for_run(None)
    stored = repo.load_call(call_id)
    assert stored.outcome_code == "PTP"
    assert len(repo.grader_results(call_id)) == len(GRADERS)


def test_enforce_mode_blocks_the_planted_number(cli, repo):
    output = invoke(cli, "call", "--seed", "demo", "--fake", "--enforce")

    assert f"! blocked: {PLANTED} (reply rejected, model asked again)" in output
    assert "ungrounded, spoken" not in output
    assert "fallback" not in output
    spoken = [line for line in output.splitlines() if "agent:" in line]
    assert not any(PLANTED in line for line in spoken)
    assert any("₹4,523.50" in line for line in spoken)
    assert "grounding v1  PASS" in output
    assert "PTP (agent_ended)" in output


def test_demo_recovers_when_the_loan_database_was_reset(cli, repo, test_databases):
    invoke(cli, "seed", "--demo")
    old_template = repo.load_seed("demo")[0].template_borrower_id
    engine = create_engine(test_databases.loan_owner)
    with engine.begin() as conn:  # as if the loan database's volume were recreated
        conn.execute(text("TRUNCATE borrowers CASCADE"))
    engine.dispose()

    output = invoke(cli, "call", "--seed", "demo", "--fake")

    assert "Re-created the demo template" in output
    assert "PTP (agent_ended)" in output
    assert repo.load_seed("demo")[0].template_borrower_id != old_template
    assert "already seeded" in invoke(cli, "seed", "--demo")


def test_every_demo_call_gets_its_own_run(cli, repo):
    invoke(cli, "call", "--seed", "demo", "--fake")
    invoke(cli, "call", "--seed", "demo", "--fake")
    assert len(repo.calls_for_run(None)) == 2


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["call", "--seed", "demo"], "--fake"),
        (["call", "--seed", "s001", "--fake"], "only plays the demo seed"),
        (["seed"], "--demo"),
        (["call", "--seed", "demo", "--fake", "--human"], "either --fake"),
        (["seed", "--demo", "--set", "pilot"], "either --demo or --set"),
        (["seed", "--set", "my-set"], "no '-'"),
    ],
)
def test_unsupported_choices_are_refused_plainly(cli, args, message):
    result = cli.invoke(app, args)
    assert result.exit_code != 0
    assert message in result.output


def test_both_sides_migrate_from_the_command_line(cli):
    assert "Loan database migrated" in invoke(cli, "migrate", target=loan_app)
    assert "Eval database migrated" in invoke(cli, "migrate")


@pytest.mark.parametrize(
    ("runner_key", "message"),
    [("", "LOAN_RUNNER_KEY is not set"), ("some-key", "isn't reachable at http://127.0.0.1:9")],
)
def test_seeding_a_set_needs_the_served_loan_system(cli, monkeypatch, runner_key, message):
    monkeypatch.setenv("LOAN_SYSTEM_URL", "http://127.0.0.1:9")  # nothing listens there
    monkeypatch.setenv("LOAN_RUNNER_KEY", runner_key)

    result = cli.invoke(app, ["seed", "--set", "pilot", "--count", "2"])

    assert result.exit_code != 0
    assert message in result.output
