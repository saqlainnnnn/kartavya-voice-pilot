"""Judge prompts (LLD §9.5): versioned, hashed, refusing a changed file under an old version."""

import shutil
from pathlib import Path

import pytest

from kartavya.judge.criteria import CRITERION_NAMES
from kartavya.judge.prompt import Prompt, PromptChanged

PROMPTS = Path(__file__).parents[2] / "judge_prompts"


def test_j1_loads_with_the_criteria_filled_in():
    j1 = Prompt.load("j1", PROMPTS)

    assert j1.version == "j1" and len(j1.content_hash) == 64
    assert all(f"**{name}**" in j1.text for name in CRITERION_NAMES)
    assert '{"coercive_tone": {"reason"' in j1.text and "{criteria}" not in j1.text


def test_an_edited_prompt_under_the_same_version_refuses(tmp_path):
    shutil.copy(PROMPTS / "j1.md", tmp_path / "j1.md")
    stored = Prompt.load("j1", tmp_path).content_hash
    (tmp_path / "j1.md").write_text((tmp_path / "j1.md").read_text() + "\nBe strict.\n")
    edited = Prompt.load("j1", tmp_path)

    edited.check_against(set())
    with pytest.raises(PromptChanged, match="new version"):
        edited.check_against({stored})
