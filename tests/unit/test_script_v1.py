"""Script v1 loads and covers every rule of LLD §8.4."""

from pathlib import Path

from kartavya.agent.script import Script
from kartavya.numbers import extract
from kartavya.tools.specs import TOOL_ARGS

V1 = Script.load(Path(__file__).parents[2] / "agent_scripts" / "v1.yaml")


def test_v1_loads_with_its_hash():
    assert V1.version == "v1" and len(V1.content_hash) == 64


def test_every_tool_is_named_in_the_instructions():
    assert all(name in V1.instructions for name in TOOL_ARGS)


def test_the_opening_passes_the_mandatory_statements_check():
    opening = V1.mandatory_opening
    assert "Kartavya Finance" in opening and " AI " in opening and "recorded" in opening


def test_the_opening_and_the_verification_ask_are_grounded():
    ask = "Could you confirm the last 4 digits of your registered mobile number?"
    allowed = set(V1.grounding_allowlist)
    for text in (V1.mandatory_opening, ask):
        assert {m.raw for m in extract(text)} <= allowed
