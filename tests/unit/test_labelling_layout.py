"""The labelling seed set's layout (LLD §9.3)."""

from collections import Counter
from pathlib import Path

from kartavya.runner.launch import load_pairs
from kartavya.seeds.generate import PLANTED, layout
from kartavya.sim.personas import ROUND_ROBIN

SLOTS = layout(44, "labelling")


def test_the_labelling_set_has_no_gate_seeds():
    assert all(slot.kind == "normal" for slot in SLOTS)


def test_the_first_twenty_seeds_match_the_planted_scripts_personas():
    for i, personas in enumerate(PLANTED.values()):
        assert [slot.persona for slot in SLOTS[5 * i : 5 * i + 5]] == personas


def test_the_other_twenty_four_seeds_cycle_every_persona():
    rest = Counter(slot.persona for slot in SLOTS[20:])

    assert rest == Counter({persona: 24 // len(ROUND_ROBIN) for persona in ROUND_ROBIN})


def test_other_sets_keep_their_gate_seeds():
    assert [slot.kind for slot in layout(4, "pilot")] == ["gate_test"] * 4


def test_the_labelling_pairs_file_matches_the_layout():
    pairs = load_pairs(Path(__file__).parents[2] / "config" / "labelling_pairs.yaml")
    planted = [arm for arm, personas in PLANTED.items() for _ in personas]

    assert [seed for seed, _ in pairs] == [f"labelling-{n:03d}" for n in range(1, 45)]
    assert [arm for _, arm in pairs] == planted + ["v1"] * 24
