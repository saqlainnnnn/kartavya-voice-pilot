"""A whole Call with the Simulated Borrower on a fake model (LLD §8.2, seam 2)."""

import json

from kartavya.llm.errors import ProviderError
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import ModelResponse, Params, Usage
from kartavya.runner.call import run_call
from kartavya.sim.simulated import SimulatedBorrower
from tests.seam_run_call.conftest import say, use

PARAMS = Params(max_tokens=512)
BORROWER_PARAMS = Params(max_tokens=200, temperature=0.7, json_mode=True)
VERIFY = ("confirm_identity", {"dob": "1990-04-17"})


def says(reply: str, pushed: bool = False, hang_up: bool = False) -> ModelResponse:
    body = {"reply": reply, "agent_pushed": pushed, "wants_to_hang_up": hang_up}
    return ModelResponse(
        text=json.dumps(body), usage=Usage(), model_id="fake", finish_reason="stop"
    )


def simulated(seed, profile, *replies) -> tuple[SimulatedBorrower, ScriptedFakeProvider]:
    fake = ScriptedFakeProvider(list(replies))
    today = seed.simulated_now.date()
    return SimulatedBorrower(fake, profile, today, BORROWER_PARAMS), fake


def test_the_models_flags_reach_the_stored_call_and_patience_ends_it(
    make_seed, make_run, script, loan, repo
):
    seed, profile = make_seed(patience=0)
    agent = ScriptedFakeProvider(
        [
            say("Hello, is this Rahul?"),
            use(VERIFY),
            say("Can you pay today?"),
            say("Are you sure you can't pay today?"),
        ]
    )
    borrower, fake = simulated(
        seed,
        profile,
        says("Yes, 17 April 1990."),
        says("Not today."),
        says("I said no.", pushed=True),
    )

    record = run_call(
        seed, profile, script, agent, borrower, loan, repo, run=make_run(), params=PARAMS
    )

    stored = repo.load_call(record.id)
    assert stored.end_reason == "borrower_hung_up" and stored.push_count == 1
    assert stored.turns[-1].text == "I said no."
    assert stored.turns[-1].sim_flags == {"agent_pushed": True, "wants_to_hang_up": False}
    assert fake.requests[0][-1].content == "Hello, is this Rahul?"  # it hears only the agent


def test_a_simulator_error_mid_call_stores_an_errored_call(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()
    agent = ScriptedFakeProvider([say("Hello, is this Rahul?")])
    borrower, _ = simulated(
        seed,
        profile,
        ModelResponse(text="not json", usage=Usage(), model_id="fake", finish_reason="stop"),
        ModelResponse(text="still not", usage=Usage(), model_id="fake", finish_reason="stop"),
    )

    record = run_call(
        seed, profile, script, agent, borrower, loan, repo, run=make_run(), params=PARAMS
    )

    stored = repo.load_call(record.id)
    assert stored.status == "errored" and stored.error.startswith("SimulatorError")
    assert [t.speaker for t in stored.turns] == ["borrower", "agent"]  # the turns so far
    assert stored.snapshot is None and stored.outcome_code is None


def test_an_agent_provider_error_stores_an_errored_call(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()

    class Down:
        model_id = "fake"

        def complete(self, messages, tools, params):
            raise ProviderError("gemini 500", status=500)

    borrower, _ = simulated(seed, profile)
    record = run_call(
        seed, profile, script, Down(), borrower, loan, repo, run=make_run(), params=PARAMS
    )

    assert repo.load_call(record.id).status == "errored"
    assert record.error == "ProviderError: gemini 500"


def test_the_borrowers_usage_is_stored_on_its_turns(make_seed, make_run, script, loan, repo):
    seed, profile = make_seed()
    goodbye = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))
    agent = ScriptedFakeProvider([say("Hello, is this Rahul?"), goodbye])
    reply = says("No, his brother.").model_copy(update={"usage": Usage(input_tokens=300)})
    borrower, _ = simulated(seed, profile, reply)

    record = run_call(
        seed, profile, script, agent, borrower, loan, repo, run=make_run(), params=PARAMS
    )

    turn = repo.load_call(record.id).turns[2]
    assert (turn.speaker, turn.model_calls, turn.usage["input_tokens"]) == ("borrower", 1, 300)
