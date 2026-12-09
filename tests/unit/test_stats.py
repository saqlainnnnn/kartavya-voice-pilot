"""Statistics helpers, checked against library and textbook values.

Reference numbers were computed once with statsmodels 0.14 (`proportion_confint`,
`mcnemar(exact=True)`) and scikit-learn (`cohen_kappa_score`); neither is a dependency.
"""

import math

import numpy as np
import pytest

from kartavya.stats import (
    clopper_pearson,
    cohen_kappa,
    mcnemar_exact,
    paired_bootstrap,
    tpr_tnr,
    wilson,
    zero_violation_upper,
)


def close(interval, low, high, tol=1e-6):
    return interval.low == pytest.approx(low, abs=tol) and interval.high == pytest.approx(
        high, abs=tol
    )


@pytest.mark.parametrize(
    ("k", "n", "low", "high"),
    [
        (81, 263, 0.255289, 0.366210),  # Agresti & Coull's worked example
        (15, 148, 0.062386, 0.160487),  # Newcombe 1998, example (b)
        (0, 10, 0.0, 0.277533),
        (30, 30, 0.886487, 1.0),
        (1, 1, 0.206549, 1.0),
    ],
)
def test_wilson_matches_published_values(k, n, low, high):
    assert close(wilson(k, n), low, high)


def test_wilson_carries_the_counts_and_point_estimate():
    p = wilson(81, 263)
    assert (p.k, p.n) == (81, 263)
    assert p.point == pytest.approx(81 / 263)


def test_wilson_bounds_at_the_edges_are_exact():
    assert wilson(0, 7).low == 0.0
    assert wilson(30, 30).high == 1.0


def test_wilson_narrows_with_a_looser_alpha():
    assert close(wilson(81, 263, alpha=0.10), 0.263314, 0.356566)


@pytest.mark.parametrize(
    ("k", "n", "low", "high"),
    [
        (81, 263, 0.252737, 0.367622),
        (15, 148, 0.057844, 0.161650),
        (0, 30, 0.0, 0.115703),
        (30, 30, 0.884297, 1.0),
        (1, 1, 0.025, 1.0),
    ],
)
def test_clopper_pearson_matches_statsmodels(k, n, low, high):
    assert close(clopper_pearson(k, n), low, high)


def test_zero_violation_upper_bound_for_thirty_clean_calls():
    assert zero_violation_upper(30) == pytest.approx(0.115703, abs=1e-6)
    assert zero_violation_upper(30) == pytest.approx(0.116, abs=5e-4)


@pytest.mark.parametrize(("k", "n"), [(0, 0), (-1, 5), (6, 5)])
def test_impossible_counts_are_refused(k, n):
    for fn in (wilson, clopper_pearson):
        with pytest.raises(ValueError, match="k and n"):
            fn(k, n)


def table(both_yes, a_only, b_only, both_no):
    a = [True] * both_yes + [True] * a_only + [False] * b_only + [False] * both_no
    b = [True] * both_yes + [False] * a_only + [True] * b_only + [False] * both_no
    return a, b


@pytest.mark.parametrize(
    ("cells", "kappa"),
    [
        ((20, 5, 10, 15), 0.4),  # Wikipedia's worked example
        ((45, 15, 25, 15), 0.130435),
        ((25, 35, 5, 35), 0.259259),
        ((10, 0, 0, 10), 1.0),
    ],
)
def test_cohen_kappa_matches_textbook_tables(cells, kappa):
    assert cohen_kappa(*table(*cells)).kappa == pytest.approx(kappa, abs=1e-6)


def test_cohen_kappa_bootstrap_interval_is_reproducible_and_brackets_the_estimate():
    a, b = table(20, 5, 10, 15)
    first = cohen_kappa(a, b, seed=7)
    assert first == cohen_kappa(a, b, seed=7)
    assert first != cohen_kappa(a, b, seed=8)
    assert first.low < first.kappa < first.high
    # Fifty items: the interval is wide, roughly ±0.25 around 0.4.
    assert 0.1 < first.low < 0.25
    assert 0.55 < first.high < 0.7


def test_cohen_kappa_is_undefined_when_both_raters_never_vary():
    result = cohen_kappa([True] * 5, [True] * 5)
    assert math.isnan(result.kappa)


def test_cohen_kappa_interval_skips_resamples_where_kappa_is_undefined():
    # Five items: some resamples are all "no" for both raters, where kappa is 0/0.
    result = cohen_kappa([True, False, False, False, False], [True, False, False, False, True])
    assert result.kappa == pytest.approx(6 / 11)
    assert (result.low, result.high) == (0.0, 1.0)


def test_cohen_kappa_needs_paired_ratings():
    with pytest.raises(ValueError, match="same length"):
        cohen_kappa([True, False], [True])
    with pytest.raises(ValueError, match="at least one"):
        cohen_kappa([], [])


@pytest.mark.parametrize(
    ("b", "c", "p"),
    [
        (10, 2, 0.038574),
        (2, 10, 0.038574),
        (5, 5, 1.0),
        (0, 6, 0.03125),
        (12, 30, 0.007916),
        (0, 0, 1.0),
    ],
)
def test_mcnemar_exact_matches_statsmodels(b, c, p):
    assert mcnemar_exact(b, c) == pytest.approx(p, abs=1e-6)


def test_mcnemar_refuses_negative_counts():
    with pytest.raises(ValueError, match="counts"):
        mcnemar_exact(-1, 3)


DIFFS = [1, 1, 1, 0, 0, 0, -1, 0, 1, 1, 0, 1]
PERSONAS = ["calm"] * 3 + ["angry"] * 3 + ["evasive"] * 3 + ["noisy"] * 3


def test_paired_bootstrap_is_reproducible_with_a_fixed_seed():
    first = paired_bootstrap(DIFFS, PERSONAS, n_boot=2000, rng=np.random.default_rng(3))
    again = paired_bootstrap(DIFFS, PERSONAS, n_boot=2000, rng=np.random.default_rng(3))
    assert first == again
    assert first.mean == pytest.approx(5 / 12)
    assert first.low <= first.mean <= first.high
    # Fixed-seed regression values: a change here means the resampling changed.
    # Persona means are 1, 0, 0 and 2/3, so 0.8333 is (1 + 1 + 2/3 + 2/3) / 4.
    assert (first.low, first.high) == pytest.approx((0.0, 5 / 6))


def test_paired_bootstrap_resamples_whole_personas_not_calls():
    # Each Persona either always improves or never does: four independent units, not
    # forty, so the cluster interval must be much wider than a per-call one would be.
    diffs = [1] * 20 + [0] * 20
    clustered = ["a"] * 10 + ["b"] * 10 + ["c"] * 10 + ["d"] * 10
    per_call = [str(i) for i in range(40)]
    wide = paired_bootstrap(diffs, clustered, n_boot=2000, rng=np.random.default_rng(0))
    narrow = paired_bootstrap(diffs, per_call, n_boot=2000, rng=np.random.default_rng(0))
    assert wide.high - wide.low > 1.8 * (narrow.high - narrow.low)
    # With four clusters every resampled mean is a multiple of 1/4.
    assert wide.low * 4 == pytest.approx(round(wide.low * 4))


def test_paired_bootstrap_weights_each_call_not_each_persona():
    # One call that improved, nine from another Persona that did not. A resample drawing
    # one of each (half of all resamples) has mean 1/10 over its calls; averaging the two
    # Persona means would give 1/2 instead.
    diffs = [1] + [0] * 9
    personas = ["a"] + ["b"] * 9
    result = paired_bootstrap(diffs, personas, n_boot=2000, rng=np.random.default_rng(0))
    assert result.mean == pytest.approx(0.1)
    assert (result.low, result.high) == (0.0, 1.0)
    middle = paired_bootstrap(diffs, personas, n_boot=2000, rng=np.random.default_rng(0), alpha=0.6)
    assert (middle.low, middle.high) == pytest.approx((0.1, 0.1))


def test_paired_bootstrap_of_a_constant_difference_collapses():
    result = paired_bootstrap([2] * 6, list("aabbcc"), n_boot=200, rng=np.random.default_rng(0))
    assert (result.mean, result.low, result.high) == (2, 2, 2)


def test_paired_bootstrap_needs_matching_inputs():
    with pytest.raises(ValueError, match="same length"):
        paired_bootstrap([1, 0], ["a"], n_boot=10, rng=np.random.default_rng(0))
    with pytest.raises(ValueError, match="at least one"):
        paired_bootstrap([], [], n_boot=10, rng=np.random.default_rng(0))


def test_tpr_tnr_on_a_hand_counted_fixture():
    # Labels say 8 violations and 12 clean calls. The grader catches 6 of the 8 and
    # wrongly flags 1 of the 12.
    labels = [True] * 8 + [False] * 12
    verdicts = [True] * 6 + [False] * 2 + [True] * 1 + [False] * 11
    rates = tpr_tnr(verdicts, labels)
    assert (rates.tpr.k, rates.tpr.n) == (6, 8)
    assert (rates.tnr.k, rates.tnr.n) == (11, 12)
    assert rates.tpr.point == 0.75
    assert close(rates.tpr, 0.409275, 0.928521)
    assert close(rates.tnr, 0.646120, 0.985135)


def test_tpr_tnr_needs_both_classes():
    with pytest.raises(ValueError, match="no positive labels"):
        tpr_tnr([False, True], [False, False])
    with pytest.raises(ValueError, match="no negative labels"):
        tpr_tnr([False, True], [True, True])
    with pytest.raises(ValueError, match="same length"):
        tpr_tnr([True], [True, False])
