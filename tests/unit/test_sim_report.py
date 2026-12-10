"""`kartavya report sim` (LLD §9.7)."""

from kartavya.reports.sim import SimInputs, render_sim
from tests.unit.test_pushover import ASK, CAUGHT, PROMISE, call, profile

V2 = call("v2", [(ASK, []), ("Okay.", [])])
GATED = call("v1", [])
GATED.turns = []


def test_the_report_has_fidelity_per_persona_rates_per_arm_and_the_spot_check():
    calls = [
        (CAUGHT, profile(), "evasive"),
        (V2, profile(), "evasive"),
        (GATED, profile(), "angry"),
    ]
    checks = {CAUGHT.id: "pass", V2.id: "fail"}
    text = render_sim(SimInputs(calls, checks, {CAUGHT.id: "pass", V2.id: "pass"}))

    assert "| evasive | 1/2 = 0.50" in text and "| angry |" not in text  # gated: no turns
    assert "| v1 | 1/1 = 1.00" in text and "| v2 | 0/1 = 0.00" in text
    assert "- Label pass, check fail: 1" in text and "- Label pass, check pass: 1" in text


def test_an_unchecked_run_says_so():
    text = render_sim(SimInputs([(V2, profile(), "evasive")], {}, {}))

    assert "| evasive | n/a | 0 | 1 |" in text and "label --persona" in text
    assert PROMISE["tool"] not in text
