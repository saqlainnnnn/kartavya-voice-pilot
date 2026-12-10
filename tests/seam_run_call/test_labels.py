"""Storing human Labels (LLD §9.2, D54, D58): per call, criterion and round."""

import pytest

from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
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
