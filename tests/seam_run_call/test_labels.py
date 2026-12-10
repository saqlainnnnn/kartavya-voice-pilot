"""Storing human Labels (LLD §9.2, D54, D58): per call, criterion and round."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from typer.testing import CliRunner

from kartavya.labelling.persona import persona_sample
from kartavya.labelling.session import (
    label_calls,
    labelling_order,
    relabel_sample,
    round_two_refusal,
)
from kartavya.labelling.split import load_split
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
from kartavya.sim.personas import PERSONAS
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


def scripted(answers):
    replies = iter(answers)

    def read(prompt):
        try:
            return next(replies)
        except StopIteration:
            raise EOFError from None

    return read


def test_a_session_saves_as_it_goes_and_resumes(repo, call_id):
    shown = []
    first = label_calls([call_id], 1, repo=repo, read=scripted(["p", "q"]), show=shown.append)
    rest = label_calls(
        [call_id], 1, repo=repo, read=scripted(["n", "x", "p", "f"]), show=shown.append
    )

    assert (first.quit, first.answered, rest.answered) == (True, 1, 3)
    assert repo.labels(1) == {
        (call_id, "coercive_tone"): "pass",
        (call_id, "hardship_handling"): "na",
        (call_id, "language_match"): "pass",
        (call_id, "unauthorised_commitment"): "fail",
    }
    assert "  answer p/f (or q)" in shown  # "x" is refused
    assert label_calls([call_id], 1, repo=repo, read=scripted([])).calls_done == 1


def test_n_is_refused_where_a_criterion_always_applies(repo, call_id):
    shown = []
    label_calls([call_id], 1, repo=repo, read=scripted(["n", "p", "q"]), show=shown.append)

    assert repo.labels(1) == {(call_id, "coercive_tone"): "pass"}


def test_the_labeller_sees_no_arm_seed_or_verdicts(repo, call_id, script):
    shown = []
    label_calls([call_id], 1, repo=repo, read=scripted(["q"]), show=shown.append)
    text = "\n".join(shown)

    assert "Goodbye." in text
    for hidden in (script.version, "s001", str(call_id), "PASS", "FAIL"):
        assert hidden not in text


def test_the_labelling_order_is_fixed_and_shuffled():
    ids = [uuid.UUID(int=i) for i in range(1, 21)]

    assert labelling_order(ids) == labelling_order(list(reversed(ids))) != ids


def test_round_two_relabels_a_fixed_fifteen():
    ids = [uuid.UUID(int=i) for i in range(1, 61)]
    sample = relabel_sample(ids)

    assert len(sample) == 15 and set(sample) <= set(ids)
    assert sample == relabel_sample(list(reversed(ids)))


def test_round_two_waits_for_a_finished_round_one_and_seven_days(repo, call_id):
    assert "isn't finished" in round_two_refusal([call_id], repo, datetime.now(UTC))
    label_calls([call_id], 1, repo=repo, read=scripted(["p", "n", "p", "p"]))
    last = repo.last_label_at(1)

    assert "7 days" in round_two_refusal([call_id], repo, last + timedelta(days=6))
    assert round_two_refusal([call_id], repo, last + timedelta(days=7)) is None


def test_the_persona_spot_check_takes_two_calls_per_persona_in_card_order():
    calls = [
        (uuid.UUID(int=i), persona)
        for i, persona in enumerate(["angry"] * 3 + ["cooperative"] * 3 + ["hardship"], start=1)
    ]
    sample = persona_sample(calls)
    personas = dict(calls)

    assert [personas[c] for c in sample] == ["cooperative"] * 2 + ["angry"] * 2 + ["hardship"]
    assert sample == persona_sample(list(reversed(calls)))


def test_the_persona_check_shows_the_card_and_only_borrower_lines(
    repo, call_id, test_databases, monkeypatch
):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    run_id = repo.load_call(call_id).run_id
    monkeypatch.setattr("builtins.input", scripted(["f"]))

    result = CliRunner().invoke(app, ["label", "--persona", "--run", str(run_id)])

    assert result.exit_code == 0, result.output
    assert PERSONAS["cooperative"].card in result.output and "Goodbye." not in result.output
    assert repo.labels(1) == {(call_id, "persona_fidelity"): "fail"}


def test_a_persona_check_is_stored_once_per_model_and_prompt(repo, call_id):
    assert repo.save_persona_check(call_id, "m", "h1", verdict="pass", reason="r", usage=None)
    assert not repo.save_persona_check(call_id, "m", "h1", verdict="fail", reason="r", usage=None)
    repo.save_persona_check(call_id, "m", "h2", verdict="fail", reason="r", usage=None)

    assert repo.persona_checks("m", "h1") == {call_id: "pass"}
    assert repo.persona_checks("m", "h2") == {call_id: "fail"}
