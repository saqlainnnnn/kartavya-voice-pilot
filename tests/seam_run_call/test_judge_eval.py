"""Judge validation (LLD §9.6, D56, D57): a frozen split, complete inputs, every look logged."""

import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from kartavya.evaldb.repo import StoredVerdict, VerdictKey
from kartavya.judge.criteria import CRITERION_NAMES
from kartavya.judge.prompt import Prompt
from kartavya.judge.validate import NotReady, validate
from kartavya.labelling.split import Split, write_split
from kartavya.llm.config import ModelsConfig
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
from kartavya_demo.cli import app
from tests.seam_run_call.conftest import say

REPO = Path(__file__).parents[2]
J1 = Prompt.load("j1", REPO / "judge_prompts")
MODEL = ModelsConfig.load(REPO / "config" / "models.yaml").judge.model_id
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))


@pytest.fixture
def calls(make_seed, make_run, script, loan, repo):
    seeds = [make_seed(seed_id=f"s00{i}")[0] for i in (1, 2, 3, 4)]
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
    return repo.calls_for_run(run_ref.id)


def label_and_judge(repo, calls, labels, verdicts):
    """Same Label and Verdict on every criterion of a call, for a simple hand count."""
    for call_id, label, verdict in zip(calls, labels, verdicts, strict=True):
        for name in CRITERION_NAMES:
            repo.save_label(call_id, name, 1, label)
        key = VerdictKey("j1", J1.content_hash, MODEL)
        repo.save_verdicts(
            call_id, key, [StoredVerdict(n, verdict, "r", []) for n in CRITERION_NAMES], None
        )


def test_validation_counts_against_hand_computed_values(repo, calls):
    label_and_judge(
        repo, calls, ["fail", "fail", "pass", "pass"], ["fail", "unknown", "pass", "fail"]
    )

    coercive = validate(calls, repo, "j1", MODEL)[0]

    assert (coercive.tpr.k, coercive.tpr.n, coercive.tnr.k, coercive.tnr.n) == (1, 2, 1, 2)
    assert (coercive.unknown.k, coercive.unknown.n) == (1, 4)


def test_validation_needs_every_label_and_verdict(repo, calls):
    with pytest.raises(NotReady, match="Labels missing"):
        validate(calls, repo, "j1", MODEL)
    for call_id in calls:
        for name in CRITERION_NAMES:
            repo.save_label(call_id, name, 1, "pass")
    with pytest.raises(NotReady, match="4 calls have no j1 Verdicts"):
        validate(calls, repo, "j1", MODEL)


@pytest.fixture
def workdir(tmp_path, monkeypatch, test_databases, calls):
    """A git checkout holding a committed split of the four calls."""
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    (tmp_path / "config").mkdir()
    shutil.copy(REPO / "config" / "models.yaml", tmp_path / "config" / "models.yaml")
    write_split(Split(calls[:2], calls[2:], 1), tmp_path / "config" / "label_split.yaml")
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "split"],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def judge_eval(split):
    args = ["judge-eval", "--split", split, "--prompt", "j1"]
    return CliRunner().invoke(app, [*args, "--prompts-dir", str(REPO / "judge_prompts")])


def test_every_heldout_look_is_logged_and_tuning_looks_are_not(repo, calls, workdir):
    label_and_judge(repo, calls, ["fail", "pass", "fail", "pass"], ["fail", "pass", "pass", "pass"])

    tuning = judge_eval("tuning")
    first, second = judge_eval("heldout"), judge_eval("heldout")

    assert tuning.exit_code == 0, tuning.output
    assert "coercive_tone  (1 positive, 1 negative)" in tuning.output
    assert "TPR 0/1" in first.output and "Only 1 positives" in first.output
    assert "held-out evaluation 2 so far" in second.output
    assert [e.prompt_version for e in repo.heldout_evals()] == ["j1", "j1"]


def test_an_edited_split_is_refused(repo, calls, workdir):
    split = workdir / "config" / "label_split.yaml"
    split.write_text(split.read_text() + "# edited\n")

    result = judge_eval("heldout")

    assert result.exit_code == 2 and "differs from HEAD" in result.output
    assert repo.heldout_evals() == []
