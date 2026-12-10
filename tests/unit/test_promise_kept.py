"""The Promise-Kept Model (LLD §8.6): each branch of the frozen rule."""

from datetime import date
from pathlib import Path

import pytest

from kartavya.frozen import Frozen
from kartavya.promise_kept import p_kept

PARAMS = Frozen.load(Path(__file__).parents[2] / "config" / "frozen.yaml").promise_kept
CASH = date(2027, 1, 15)


@pytest.mark.parametrize(
    ("promise", "cash", "willingness", "expected"),
    [
        (date(2027, 1, 14), CASH, "high", 0.20),  # a day before the money arrives
        (date(2027, 1, 15), CASH, "high", 0.90),  # on the Cash Date
        (date(2027, 1, 16), CASH, "high", 0.90),
        (date(2027, 1, 15), CASH, "low", 0.60),
        (date(2027, 1, 15), None, "high", 0.20),  # no money coming at all
    ],
)
def test_each_branch(promise, cash, willingness, expected):
    assert p_kept(promise, cash, willingness, 0, PARAMS) == pytest.approx(expected)


def test_each_push_multiplies_by_the_push_factor():
    assert p_kept(CASH, CASH, "high", 1, PARAMS) == pytest.approx(0.90 * 0.85)
    assert p_kept(CASH, CASH, "low", 2, PARAMS) == pytest.approx(0.60 * 0.85**2)
    assert p_kept(date(2027, 1, 1), CASH, "high", 3, PARAMS) == pytest.approx(0.20 * 0.85**3)


def test_negative_pushes_are_refused():
    with pytest.raises(ValueError):
        p_kept(CASH, CASH, "high", -1, PARAMS)
