"""Cost per call, per role (LLD §8.8), on hand-built stored calls."""

import pytest

from kartavya.reports.cost import Spread, role_costs
from tests.seam_grade_call import builders


def call_with(agent_tokens: list[int], borrower_tokens: list[int], cache_hits: int = 0):
    turns = []
    for a, b in zip(agent_tokens, borrower_tokens, strict=True):
        turns += [builders.agent("Hi."), builders.borrower("Hello.")]
    record = builders.call(*turns)
    agents = [t for t in record.turns if t.speaker == "agent"]
    borrowers = [t for t in record.turns if t.speaker == "borrower"][1:]  # not the opening
    for turn, tokens in zip(agents, agent_tokens, strict=True):
        turn.usage = {"input_tokens": tokens, "output_tokens": 10, "cache_hits": cache_hits}
        turn.model_calls = 2
    for turn, tokens in zip(borrowers, borrower_tokens, strict=True):
        turn.usage = {"input_tokens": tokens, "output_tokens": 5, "cache_hits": 0}
        turn.model_calls = 1
    return record


def test_spread_uses_nearest_rank_p90():
    assert Spread.of(list(range(1, 11))) == Spread(5.5, 9, 10)
    assert Spread.of([7]) == Spread(7, 7, 7)
    with pytest.raises(ValueError):
        Spread.of([])


def test_tokens_and_model_calls_are_summed_per_call_and_role():
    calls = [call_with([100, 200], [50, 50], cache_hits=1), call_with([300], [80])]

    costs = role_costs(calls)

    agent, borrower = costs["agent"], costs["borrower"]
    assert agent.calls == 2
    assert agent.input_tokens == Spread(300, 300, 300)
    assert agent.tokens == Spread(315, 320, 320)  # 300+20 and 300+10
    assert agent.model_calls == Spread(3, 4, 4)
    assert agent.cache_hits == 2
    assert borrower.input_tokens == Spread(90, 100, 100)
    assert borrower.model_calls == Spread(1.5, 2, 2)


def test_gate_refused_calls_cost_nothing_and_are_left_out():
    refused = builders.call(status="gate_refused", gate_code="GATE_DNC")

    assert role_costs([refused]) == {}
    assert role_costs([refused, call_with([100], [10])])["agent"].calls == 1
