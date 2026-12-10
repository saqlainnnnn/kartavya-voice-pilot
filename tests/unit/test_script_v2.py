"""Script v2 (LLD §9.8): v1 plus an early date ask and up to 3 Pushes, and nothing else."""

import difflib
from pathlib import Path

from kartavya.agent.script import Script

SCRIPTS = Path(__file__).parents[2] / "agent_scripts"
V1 = Script.load(SCRIPTS / "v1.yaml")
V2 = Script.load(SCRIPTS / "v2.yaml")


def test_v2_keeps_everything_but_the_instructions():
    assert V2.version == "v2"
    assert V2.model_dump(exclude={"version", "instructions", "content_hash"}) == V1.model_dump(
        exclude={"version", "instructions", "content_hash"}
    )


def test_v2_changes_only_rules_4_and_6():
    changed = [
        line[2:].strip()
        for line in difflib.ndiff(V1.instructions.splitlines(), V2.instructions.splitlines())
        if line.startswith("- ")
    ]

    assert changed[0].startswith("4.") and changed[1].startswith("6.")
    assert all(
        line.startswith(("4.", "6.", "callback", "politely", "CALLBACK")) for line in changed
    )
    assert "ask which date they can pay by" in V2.instructions
    assert "up to 3 times in all" in V2.instructions
