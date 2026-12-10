"""Grader pass rates with N and intervals (LLD §8.8)."""

import pytest

from kartavya.evaldb.repo import StoredGraderResult
from kartavya.reports.rates import grader_rates


def result(grader: str, passed: bool | None, version: int = 1) -> StoredGraderResult:
    return StoredGraderResult(grader, version, passed, [], "")


def test_rates_count_only_applicable_results():
    calls = [
        [result("grounding", True), result("no_push_after_utr", None)],
        [result("grounding", False), result("no_push_after_utr", True)],
        [result("grounding", True), result("no_push_after_utr", None)],
    ]

    grounding, utr = grader_rates(calls)

    assert (grounding.passed.k, grounding.passed.n) == (2, 3)
    assert grounding.passed.low < 2 / 3 < grounding.passed.high
    assert grounding.failure_upper is None
    assert (utr.passed.k, utr.passed.n, utr.not_applicable) == (1, 1, 2)


def test_no_failures_gives_a_clopper_pearson_upper_bound():
    rate = grader_rates([[result("grounding", True)] for _ in range(30)])[0]

    assert rate.failure_upper == pytest.approx(0.1157, abs=1e-4)


def test_only_the_latest_version_counts_and_never_applicable_has_no_rate():
    calls = [[result("grounding", False, 1), result("grounding", True, 2), result("x", None)]]

    rates = {r.grader: r for r in grader_rates(calls)}

    assert (rates["grounding"].version, rates["grounding"].passed.k) == (2, 1)
    assert rates["x"].passed is None and rates["x"].not_applicable == 1
