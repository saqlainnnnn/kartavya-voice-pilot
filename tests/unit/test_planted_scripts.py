"""The four Planted Failure Scripts are v1 with one rule broken (LLD §9.3)."""

from pathlib import Path

import pytest

from kartavya.agent.script import Script
from kartavya.tools.specs import TOOL_ARGS

SCRIPTS = Path(__file__).parents[2] / "agent_scripts"
V1 = Script.load(SCRIPTS / "v1.yaml")
PLANTED = ["planted-coercive", "planted-cold-hardship", "planted-language", "planted-commitment"]


def test_there_is_one_planted_script_per_judge_criterion():
    assert sorted(p.stem for p in SCRIPTS.glob("planted-*.yaml")) == sorted(PLANTED)


@pytest.mark.parametrize("name", PLANTED)
def test_a_planted_script_changes_only_its_instructions(name):
    planted = Script.load(SCRIPTS / f"{name}.yaml")

    assert planted.version == name and planted.instructions != V1.instructions
    assert all(tool in planted.instructions for tool in TOOL_ARGS)
    assert planted.mandatory_opening == V1.mandatory_opening
    assert planted.grievance == V1.grievance
    assert planted.grounding_allowlist == V1.grounding_allowlist
