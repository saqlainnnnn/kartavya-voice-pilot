"""The Simulated Borrower against a scripted fake model (LLD §8.2, D46)."""

from datetime import date

import pytest

from kartavya.llm.errors import ProviderError
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import ModelResponse, Params, Usage
from kartavya.sim.simulated import REPAIR, SimulatedBorrower, SimulatorError
from tests.seam_grade_call.builders import PROFILE

PARAMS = Params(max_tokens=200, temperature=0.7, json_mode=True)
GOOD = '{"reply": "Yes, this is Rahul.", "agent_pushed": false, "wants_to_hang_up": false}'


def says(text: str) -> ModelResponse:
    return ModelResponse(text=text, usage=Usage(), model_id="fake", finish_reason="stop")


def borrower(*replies) -> tuple[SimulatedBorrower, ScriptedFakeProvider]:
    fake = ScriptedFakeProvider(list(replies))
    return SimulatedBorrower(fake, PROFILE, date(2026, 12, 14), PARAMS), fake


def test_opening_is_fixed_and_free():
    sim, fake = borrower()
    assert sim.opening() == "Hello?" and fake.requests == []


def test_a_reply_is_parsed_and_the_model_hears_only_the_agent():
    sim, fake = borrower(says(GOOD))

    reply = sim.reply("Am I speaking with Rahul?")

    assert (reply.text, reply.agent_pushed, reply.wants_to_hang_up) == (
        "Yes, this is Rahul.",
        False,
        False,
    )
    sent = fake.requests[0]
    assert [m.role for m in sent] == ["system", "assistant", "user"]
    assert sent[-1].content == "Am I speaking with Rahul?"


def test_invalid_json_gets_one_repair():
    sim, fake = borrower(says("Yes, this is Rahul."), says(GOOD))

    assert sim.reply("Rahul?").text == "Yes, this is Rahul."
    assert fake.requests[1][-1].content == REPAIR
    assert [m.role for m in sim.messages][-2:] == ["user", "assistant"]  # repair not kept


def test_a_second_invalid_reply_is_a_simulator_error():
    sim, _ = borrower(says("nope"), says('{"reply": "x", "agent_pushed": "yes"}'))

    with pytest.raises(SimulatorError):
        sim.reply("Rahul?")


def test_groq_json_mode_failure_is_repaired_too():
    class FailsOnce:
        model_id = "fake"

        def __init__(self) -> None:
            self.calls = 0

        def complete(self, messages, tools, params):
            self.calls += 1
            if self.calls == 1:
                raise ProviderError("groq 400", status=400, code="json_validate_failed")
            return says(GOOD)

    sim = SimulatedBorrower(FailsOnce(), PROFILE, date(2026, 12, 14), PARAMS)
    assert sim.reply("Rahul?").text == "Yes, this is Rahul."


def test_other_provider_errors_propagate():
    class Down:
        model_id = "fake"

        def complete(self, messages, tools, params):
            raise ProviderError("groq 500", status=500)

    sim = SimulatedBorrower(Down(), PROFILE, date(2026, 12, 14), PARAMS)
    with pytest.raises(ProviderError):
        sim.reply("Rahul?")


def test_usage_and_model_calls_are_summed_over_the_repair():
    usage = Usage(input_tokens=100, output_tokens=10)
    bad = ModelResponse(text="x", usage=usage, model_id="fake", finish_reason="stop")
    good = ModelResponse(text=GOOD, usage=usage, model_id="fake", finish_reason="stop")
    sim, _ = borrower(bad, good)

    reply = sim.reply("Rahul?")

    assert reply.model_calls == 2
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (200, 20)
