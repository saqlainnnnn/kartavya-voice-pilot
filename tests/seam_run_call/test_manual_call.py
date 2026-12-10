"""A hand-run Call (LLD §8.7): you type the Borrower; it's stored uncounted and graded."""

from pathlib import Path

from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import Params
from kartavya.runner.manual import play_manual
from kartavya.sim.human import HumanBorrower
from tests.seam_run_call.conftest import say

V1 = Path(__file__).parents[2] / "agent_scripts" / "v1.yaml"
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))


def test_a_typed_call_is_stored_uncounted_and_graded(make_seed, loan, repo):
    seed, _ = make_seed()
    lines = ["No, this is his brother."]
    agent = ScriptedFakeProvider([say("Hello, is this Rahul?"), GOODBYE])
    borrower = HumanBorrower(lambda prompt: lines.pop(0), lambda text: None)

    record = play_manual(
        seed.id,
        V1,
        "log_only",
        loan=loan,
        repo=repo,
        agent=agent,
        params=Params(max_tokens=512),
        borrower=borrower,
    )

    stored = repo.load_call(record.id)
    assert (stored.arm, stored.counted, stored.outcome_code) == ("v1", False, "WRONG_PARTY")
    assert stored.turns[2].text == "No, this is his brother."
    assert repo.grader_results(record.id)
