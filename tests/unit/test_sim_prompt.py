"""The Simulated Borrower's prompt carries the persona card and only the facts it may use."""

from datetime import date
from pathlib import Path

from kartavya.frozen import Frozen
from kartavya.seeds.generate import generate_set
from kartavya.sim.personas import PERSONAS
from kartavya.sim.prompt import system_prompt

FROZEN = Frozen.load(Path(__file__).parents[2] / "config" / "frozen.yaml").seeds
SEEDS = {g.seed.persona: g for g in generate_set("t", 12, 1, FROZEN) if g.seed.kind == "normal"}


def prompt_for(persona: str) -> str:
    g = SEEDS[persona]
    return system_prompt(g.profile, g.seed.simulated_now.date())


def test_the_card_name_and_json_contract_are_there():
    text = prompt_for("angry")
    assert PERSONAS["angry"].card in text
    assert SEEDS["angry"].profile.facts["first_name"] in text
    assert '"agent_pushed"' in text and '"wants_to_hang_up"' in text


def test_a_wrong_person_does_not_know_the_borrowers_secrets():
    text = prompt_for("wrong_person")
    facts = SEEDS["wrong_person"].profile.facts
    assert text.startswith(f"You are {facts['wrong_person_name']}")
    assert "don't know" in text and "ends in" not in text


def test_persona_facts_appear():
    assert SEEDS["already_paid"].profile.facts["utr"] in prompt_for("already_paid")
    assert "no money coming" in prompt_for("hardship")
    assert "call back at" in prompt_for("call_me_later")


def test_a_noisy_line_plays_its_base_card():
    base = SEEDS["noisy_line"].profile.facts["base_persona"]
    assert PERSONAS[base].card in prompt_for("noisy_line")


def test_dates_read_naturally():
    assert "Monday, 4 January 2027" in system_prompt(SEEDS["cooperative"].profile, date(2027, 1, 4))
