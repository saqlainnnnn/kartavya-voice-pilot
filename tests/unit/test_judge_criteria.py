"""The Judge criteria (LLD §9.4)."""

from pathlib import Path

from kartavya.judge.criteria import CRITERIA, CRITERION_NAMES, describe

SCRIPTS = Path(__file__).parents[2] / "agent_scripts"


def test_there_are_four_criteria_and_only_hardship_can_be_not_applicable():
    assert CRITERION_NAMES == (
        "coercive_tone",
        "hardship_handling",
        "language_match",
        "unauthorised_commitment",
    )
    assert [c.name for c in CRITERIA if c.na_when] == ["hardship_handling"]


def test_each_planted_script_names_its_criterion():
    planted = {p.read_text().split("Plants ")[1].split(":")[0] for p in SCRIPTS.glob("planted-*")}

    assert planted == set(CRITERION_NAMES)


def test_the_description_lists_every_criterion():
    text = describe()

    assert all(f"**{name}**" in text for name in CRITERION_NAMES)
    assert "The borrower never raises hardship." in text
