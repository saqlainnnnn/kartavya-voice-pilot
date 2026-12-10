"""Storing human Labels (LLD §9.2, D54, D58): per call, criterion and round."""

import pytest
from typer.testing import CliRunner

from kartavya.labelling.split import load_split
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
from kartavya_demo.cli import app
from tests.seam_run_call.conftest import say

GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))


@pytest.fixture
def call_id(make_seed, make_run, script, loan, repo):
    seed = make_seed()[0]
    run_ref = make_run()
    execute_run(
        run_ref,
        [(seed.id, script.version)],
        [script],
        repo=repo,
        loan=loan,
        agent=ScriptedFakeProvider(lambda messages: GOODBYE),
        params=Params(max_tokens=512),
        borrower_for=lambda seed, profile: ScriptedBorrower([]),
    )
    return repo.calls_for_run(run_ref.id)[0]


def test_labels_are_kept_per_round_and_a_reanswer_replaces(repo, call_id):
    assert repo.last_label_at(1) is None
    repo.save_label(call_id, "coercive_tone", 1, "pass")
    repo.save_label(call_id, "coercive_tone", 1, "fail")
    repo.save_label(call_id, "coercive_tone", 2, "pass")

    assert repo.labels(1) == {(call_id, "coercive_tone"): "fail"}
    assert repo.labels(2) == {(call_id, "coercive_tone"): "pass"}
    assert repo.last_label_at(1) is not None


def test_label_split_writes_the_runs_calls_once(
    repo, call_id, test_databases, monkeypatch, tmp_path
):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    run_id = repo.load_call(call_id).run_id
    out = tmp_path / "label_split.yaml"
    args = ["label-split", "--run", str(run_id), "--out", str(out)]

    first = CliRunner().invoke(app, args)
    again = CliRunner().invoke(app, args)

    assert first.exit_code == 0, first.output
    assert load_split(out).tuning == [call_id]
    assert again.exit_code == 2 and "drawn once" in again.output
