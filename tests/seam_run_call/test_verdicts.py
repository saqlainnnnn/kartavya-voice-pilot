"""Storing Judge Verdicts (LLD §9.2, D51): per prompt version and model, never overwritten."""

import pytest

from kartavya.evaldb.repo import StoredVerdict, VerdictKey
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
from tests.seam_run_call.conftest import say

GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))
J1 = VerdictKey("j1", "hash-1", "judge-model")
PASS = StoredVerdict("coercive_tone", "pass", "Polite throughout.", [])
FAIL = StoredVerdict("coercive_tone", "fail", "Shamed them.", [2])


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


def test_verdicts_are_stored_once_per_prompt_version_and_model(repo, call_id):
    assert repo.save_verdicts(call_id, J1, [PASS], {"input_tokens": 10})
    assert not repo.save_verdicts(call_id, J1, [FAIL], None)

    assert repo.verdicts(call_id, "j1", "judge-model") == [PASS]


def test_a_new_prompt_version_sits_beside_the_old_one(repo, call_id):
    repo.save_verdicts(call_id, J1, [PASS], None)
    repo.save_verdicts(call_id, VerdictKey("j2", "hash-2", "judge-model"), [FAIL], None)

    assert repo.verdicts(call_id, "j1", "judge-model") == [PASS]
    assert repo.verdicts(call_id, "j2", "judge-model") == [FAIL]


def test_the_prompt_hashes_stored_under_a_version(repo, call_id):
    repo.save_verdicts(call_id, J1, [PASS], None)

    assert repo.verdict_prompt_hashes("j1") == {"hash-1"}
    assert repo.verdict_prompt_hashes("j2") == set()


def test_every_heldout_evaluation_is_logged_in_order(repo):
    repo.log_heldout_eval(J1, {"coercive_tone": {"kappa": 0.5}})
    repo.log_heldout_eval(VerdictKey("j2", "hash-2", "judge-model"), {})

    logged = repo.heldout_evals()
    assert [e.prompt_version for e in logged] == ["j1", "j2"]
    assert logged[0].result == {"coercive_tone": {"kappa": 0.5}}
