"""Running a Run (LLD §8.5): interleaved Arms, each call graded, resumable."""

from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
from tests.seam_run_call.conftest import say

PARAMS = Params(max_tokens=512)
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))


def run(repo, loan, run_ref, seed_ids, arms):
    return execute_run(
        run_ref,
        seed_ids,
        arms,
        repo=repo,
        loan=loan,
        agent=ScriptedFakeProvider(lambda messages: GOODBYE),
        params=PARAMS,
        borrower_for=lambda seed, profile: ScriptedBorrower([]),
    )


def test_arms_interleave_per_seed_and_every_call_is_graded(make_seed, make_run, script, loan, repo):
    seeds = [make_seed(seed_id=f"s00{i}")[0].id for i in (1, 2)]
    arms = [script, script.model_copy(update={"version": "b"})]
    run_ref = make_run()

    summary = run(repo, loan, run_ref, seeds, arms)

    calls = [repo.load_call(c) for c in repo.calls_for_run(run_ref.id)]
    assert [(c.seed_id, c.arm) for c in calls] == [
        ("s001", script.version),
        ("s001", "b"),
        ("s002", script.version),
        ("s002", "b"),
    ]
    assert (summary.ran, summary.skipped, summary.statuses["finished"]) == (4, 0, 4)
    assert all(repo.grader_results(c.id) for c in calls)
    assert repo.run_status(run_ref.id) == ("completed", None)


def test_a_resumed_run_skips_what_it_already_holds(make_seed, make_run, script, loan, repo):
    first, second = (make_seed(seed_id=f"s00{i}")[0].id for i in (1, 2))
    run_ref = make_run()
    run(repo, loan, run_ref, [first], [script])

    summary = run(repo, loan, run_ref, [first, second], [script])

    assert (summary.ran, summary.skipped) == (1, 1)
    assert len(repo.calls_for_run(run_ref.id)) == 2
