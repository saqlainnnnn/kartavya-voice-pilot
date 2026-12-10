"""The Label split (LLD §9.4, D55): deterministic, stratified, never overwritten."""

import random
import uuid
from collections import Counter

import pytest

from kartavya.labelling.split import SplitExists, draw_split, load_split, stratum, write_split

PLANTED = ["planted-coercive", "planted-cold-hardship", "planted-language", "planted-commitment"]
CALLS = [(uuid.uuid4(), arm) for arm in PLANTED for _ in range(5)] + [
    (uuid.uuid4(), "v1") for _ in range(40)
]
ARMS = dict(CALLS)


def test_the_same_calls_and_seed_give_the_same_split_in_any_order():
    shuffled = CALLS[:]
    random.Random(7).shuffle(shuffled)

    assert draw_split(CALLS, 1) == draw_split(shuffled, 1)
    assert draw_split(CALLS, 1) != draw_split(CALLS, 2)


def test_the_split_is_thirty_thirty_and_every_planted_script_is_on_both_sides():
    split = draw_split(CALLS, 1)
    tuning = Counter(stratum(ARMS[c]) for c in split.tuning)
    heldout = Counter(stratum(ARMS[c]) for c in split.heldout)

    assert (len(split.tuning), len(split.heldout)) == (30, 30)
    assert set(split.tuning).isdisjoint(split.heldout)
    assert (tuning["unplanted"], heldout["unplanted"]) == (20, 20)
    assert all(tuning[arm] >= 2 and heldout[arm] >= 2 for arm in PLANTED)
    assert sum(tuning[arm] for arm in PLANTED) == 10


def test_the_split_is_written_once_and_reads_back(tmp_path):
    path = tmp_path / "label_split.yaml"
    split = draw_split(CALLS, 1)
    write_split(split, path)

    assert load_split(path) == split
    with pytest.raises(SplitExists, match="drawn once"):
        write_split(draw_split(CALLS, 2), path)
