"""`kartavya report ab` (LLD §9.8): an A/B run under a frozen plan becomes ab.md."""

import shutil
from pathlib import Path

import yaml
from typer.testing import CliRunner

from kartavya.analysis.plan import Plan
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import cross, execute_run
from kartavya.sim.borrower import ScriptedBorrower
from kartavya_demo.cli import app
from tests.seam_run_call.conftest import say

REPO = Path(__file__).parents[2]
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))
SUNDAY = "2026-12-20T10:30:00+05:30"


def test_the_report_pairs_the_arms_names_a_winner_and_diffs_the_scripts(
    make_seed, repo, script, loan, test_databases, monkeypatch, tmp_path
):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    arm_b = script.model_copy(update={"version": "b"})
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    base = scripts_dir / f"{script.version}.yaml"
    shutil.copy(REPO / "tests" / "seam_run_call" / "script.yaml", base)
    (scripts_dir / "b.yaml").write_text(base.read_text() + "# b\n")
    plan_path = tmp_path / "ab_plan.yaml"
    plan_data = yaml.safe_load((REPO / "config" / "ab_plan.yaml").read_text())
    plan_path.write_text(yaml.safe_dump({**plan_data, "arms": [script.version, "b"], "n": 2}))
    plan = Plan.load(plan_path)
    seeds = [make_seed(seed_id=f"s00{i}")[0].id for i in (1, 2)]
    seeds.append(make_seed(seed_id="s003", simulated_now=SUNDAY)[0].id)
    manifest = {"plan": {"path": str(plan_path), "hash": plan.content_hash}}
    run_ref = repo.create_run(name="ab", kind="dev", manifest=manifest)
    execute_run(
        run_ref,
        cross(seeds, [script.version, "b"]),
        [script, arm_b],
        repo=repo,
        loan=loan,
        agent=ScriptedFakeProvider(lambda messages: GOODBYE),
        params=Params(max_tokens=512),
        borrower_for=lambda seed, profile: ScriptedBorrower([]),
    )

    result = CliRunner().invoke(
        app,
        [
            "report",
            "ab",
            "--run",
            str(run_ref.id),
            "--scripts-dir",
            str(scripts_dir),
            "--out-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0, result.output
    text = (tmp_path / str(run_ref.id) / "ab.md").read_text()
    assert "2 pairs (plan: 2), 0 dropped, 1 gate seeds kept out" in text
    assert f"**{script.version}**. No difference" in text and "No detectable difference" in text
    assert "| expected_promises_kept (primary) | 2 |" in text
    assert (
        "| agent_tokens | 2 | 120.000" in text and "| violations_per_call (guardrail) | 2 |" in text
    )
    assert "+# b" in text


def test_a_run_without_a_plan_is_refused(repo, test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    run_ref = repo.create_run(name="loose", kind="dev", manifest={})

    result = CliRunner().invoke(app, ["report", "ab", "--run", str(run_ref.id)])

    assert result.exit_code == 2 and "frozen plan" in result.output
