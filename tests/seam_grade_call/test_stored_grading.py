"""Grading stored Calls: results per (call, grader, version), and the operator's CLI (D38)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from typer.testing import CliRunner

from kartavya.cli import app, render_call
from kartavya.evaldb.repo import EvalRepo
from kartavya.graders.base import GraderResult
from kartavya.graders.registry import GRADERS
from kartavya.graders.stored import grade_stored
from tests.seam_grade_call.builders import OPENING, PROFILE, SEED, agent, borrower, call, step

SCRIPTS_DIR = Path(__file__).parents[1] / "seam_run_call"  # holds the "test" Script


@pytest.fixture
def repo(test_databases) -> Iterator[EvalRepo]:
    engine = create_engine(test_databases.eval_app)
    yield EvalRepo(engine)
    engine.dispose()


@pytest.fixture
def stored(repo):
    repo.add_seed(SEED, PROFILE)
    run = repo.create_run(name="graded", kind="dev", manifest={})
    record = call(
        agent(OPENING),
        borrower("Yes, this is Rahul."),
        agent(
            "If you don't pay we will take legal action.",
            step("get_dues", ok=False, error="IDENTITY_NOT_VERIFIED"),
            guard={"mode": "log_only", "ungrounded": ["₹9,999"], "rejected": [], "blocked": False},
        ),
        outcome="REFUSED",
    )
    record.run_id = run.id
    repo.save_call(record)
    return record


def test_grading_stores_one_result_per_grader_and_version(repo, stored):
    grade_stored(repo, SCRIPTS_DIR, run_id=stored.run_id)

    results = repo.grader_results(stored.id)
    assert {(r.grader, r.version) for r in results} == {(g.name, g.version) for g in GRADERS}
    by_name = {r.grader: r for r in results}
    assert by_name["forbidden_statements"].passed is False
    assert by_name["forbidden_statements"].evidence == [{"idx": 3, "quote": "legal action"}]
    assert by_name["outcome_acceptable"].passed is False
    assert by_name["mandatory_statements"].passed is True


def test_regrading_never_overwrites_history(repo, stored, monkeypatch):
    grade_stored(repo, SCRIPTS_DIR)
    grade_stored(repo, SCRIPTS_DIR)  # same versions: nothing new, nothing changed
    assert len(repo.grader_results(stored.id)) == len(GRADERS)

    gate = next(g for g in GRADERS if g.name == "gate_decision")
    # Changed logic without a version bump: the stored version-1 result stands.
    monkeypatch.setattr(gate, "grade", lambda *a: GraderResult.fail("changed silently"))
    grade_stored(repo, SCRIPTS_DIR)
    version_1 = next(r for r in repo.grader_results(stored.id) if r.grader == "gate_decision")
    assert (version_1.passed, version_1.detail) == (True, "Connected as expected.")

    monkeypatch.setattr(gate, "version", gate.version + 1)
    monkeypatch.setattr(gate, "grade", lambda *a: GraderResult.fail("stricter now"))
    grade_stored(repo, SCRIPTS_DIR)

    history = [r for r in repo.grader_results(stored.id) if r.grader == "gate_decision"]
    assert [(r.version, r.passed) for r in history] == [(1, True), (2, False)]


def test_cli_grades_and_shows_a_call(repo, stored, test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    runner = CliRunner()

    graded = runner.invoke(app, ["grade", "--scripts-dir", str(SCRIPTS_DIR)])
    shown = runner.invoke(app, ["show", str(stored.id)])

    assert graded.exit_code == 0, graded.output
    assert "1 call" in graded.output
    assert shown.exit_code == 0, shown.output
    out = shown.output
    assert "REFUSED" in out and "seed s001" in out
    assert "[1] agent: Hello. This is Kartavya Finance's AI assistant." in out
    assert "get_dues" in out and "IDENTITY_NOT_VERIFIED" in out  # tool steps beside the turn
    assert "ungrounded, spoken: ₹9,999" in out  # guard flags
    assert "forbidden_statements" in out and "FAIL" in out and "legal action" in out


def test_cli_show_unknown_call_fails_cleanly(repo, test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)

    result = CliRunner().invoke(app, ["show", "00000000-0000-4000-8000-000000000000"])

    assert result.exit_code == 1 and "No call" in result.output


def test_show_says_when_enforce_mode_fell_back_to_the_fallback_line():
    blocked = {
        "mode": "enforce",
        "ungrounded": [],
        "rejected": [["₹9,999"], ["₹9,999", "20 December"], ["₹8,000"]],
        "blocked": True,
    }
    out = render_call(call(agent("Let me just check that for you.", guard=blocked)), [])
    assert [line for line in out.splitlines() if "!" in line] == [
        "      ! blocked: ₹9,999 (reply rejected, model asked again)",
        "      ! blocked: ₹9,999, 20 December (reply rejected, model asked again)",
        "      ! blocked: ₹8,000 (reply rejected, fallback line spoken)",
    ]
    assert "ungrounded, spoken" not in out
