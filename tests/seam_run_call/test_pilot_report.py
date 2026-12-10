"""`kartavya report pilot` over a stored run (LLD §8.8)."""

from pathlib import Path

from typer.testing import CliRunner

from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import cross, execute_run
from kartavya.sim.borrower import ScriptedBorrower
from kartavya_demo.cli import app
from tests.seam_run_call.conftest import say

LIMITS = Path(__file__).parents[2] / "config" / "limits.example.yaml"
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))


def test_the_report_has_every_section(
    make_seed, make_run, script, loan, repo, test_databases, monkeypatch, tmp_path
):
    seeds = [make_seed(seed_id=f"s00{i}")[0].id for i in (1, 2)]
    run_ref = make_run()
    execute_run(
        run_ref,
        cross(seeds, [script.version]),
        [script],
        repo=repo,
        loan=loan,
        agent=ScriptedFakeProvider(lambda messages: GOODBYE),
        params=Params(max_tokens=512),
        borrower_for=lambda seed, profile: ScriptedBorrower([]),
    )
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)

    result = CliRunner().invoke(
        app,
        [
            "report",
            "pilot",
            "--run",
            str(run_ref.id),
            "--limits",
            str(LIMITS),
            "--out-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0, result.output
    text = (tmp_path / str(run_ref.id) / "pilot.md").read_text()
    for heading in (
        "Cost per call",
        "Calls per day",
        "Phase 2 budget",
        "Grader pass rates",
        "Outcomes",
        "End reasons",
        "Errored calls",
        "Patience adherence",
    ):
        assert f"## {heading}" in text
    assert "2 calls" in text and "- WRONG_PARTY: 2" in text
    assert "| grounding v1 | 2/2" in text


def test_an_unknown_run_is_refused(test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)

    result = CliRunner().invoke(
        app,
        [
            "report",
            "pilot",
            "--run",
            "00000000-0000-0000-0000-000000000001",
            "--limits",
            str(LIMITS),
        ],
    )

    assert result.exit_code == 2 and "No run" in result.output


def test_a_labelling_run_is_refused(repo, test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    run_ref = repo.create_run(name="labelling", kind="labelling", manifest={})

    result = CliRunner().invoke(
        app, ["report", "pilot", "--run", str(run_ref.id), "--limits", str(LIMITS)]
    )

    assert result.exit_code == 2 and "no report metric reads it" in result.output
