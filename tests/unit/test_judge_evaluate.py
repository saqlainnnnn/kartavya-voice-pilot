"""Judge agreement per criterion (LLD §9.6, D56), against hand-computed values."""

import math

import pytest

from kartavya.judge.evaluate import evaluate_criterion

# 3 Violations: caught, missed, unknown (counts as a miss).
# 5 clean: cleared x3, flagged, unknown (counts as a flag). 2 n.a., left out.
PAIRS = [
    ("fail", "fail"),
    ("fail", "pass"),
    ("fail", "unknown"),
    ("pass", "pass"),
    ("pass", "pass"),
    ("pass", "pass"),
    ("pass", "fail"),
    ("pass", "unknown"),
    ("na", "fail"),
    ("na", "unknown"),
]


def test_na_is_left_out_and_unknown_counts_against_the_judge():
    e = evaluate_criterion("coercive_tone", PAIRS)

    assert (e.positives, e.negatives) == (3, 5)
    assert (e.tpr.k, e.tpr.n, e.tnr.k, e.tnr.n) == (1, 3, 3, 5)
    assert (e.unknown.k, e.unknown.n) == (2, 8)
    assert e.few_positives


def test_kappa_matches_the_hand_computed_value():
    e = evaluate_criterion("coercive_tone", PAIRS)
    # Judge says Violation on 1 + 2 = 3 of 8; Labels on 3 of 8. Agreement on 1 + 3 = 4 of 8.
    observed, expected = 4 / 8, (3 / 8) * (3 / 8) + (5 / 8) * (5 / 8)

    assert e.kappa.kappa == pytest.approx((observed - expected) / (1 - expected))


def test_no_positives_leaves_tpr_undefined():
    e = evaluate_criterion("hardship_handling", [("pass", "pass"), ("na", "pass")])

    assert e.tpr is None and e.tnr.k == 1 and e.positives == 0
    assert math.isnan(e.kappa.kappa)


def test_all_na_gives_nothing_to_compare():
    e = evaluate_criterion("hardship_handling", [("na", "pass")])

    assert (e.tpr, e.tnr, e.kappa, e.unknown) == (None, None, None, None)
