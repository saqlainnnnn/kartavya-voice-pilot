"""`kartavya report judge` (LLD §9.6, D57, D58)."""

import uuid
from datetime import UTC, datetime

import pytest

from kartavya.evaldb.repo import HeldoutEval
from kartavya.judge.evaluate import evaluate_criterion
from kartavya.judge.validate import as_record
from kartavya.reports.judge import render_judge, self_agreement

A, B, C, D = (uuid.UUID(int=i) for i in range(1, 5))
FIRST = {
    (A, "coercive_tone"): "fail",
    (B, "coercive_tone"): "pass",
    (C, "coercive_tone"): "pass",
    (D, "coercive_tone"): "fail",
    (A, "hardship_handling"): "na",
}
SECOND = {
    (A, "coercive_tone"): "fail",
    (B, "coercive_tone"): "fail",
    (C, "coercive_tone"): "pass",
    (D, "coercive_tone"): "fail",
    (A, "hardship_handling"): "pass",
}


def test_self_agreement_leaves_out_na_and_pools_criteria():
    agreement = self_agreement(FIRST, SECOND)
    # Round 1 fail on 2 of 4, round 2 on 3 of 4; agree on 3 of 4.
    observed, expected = 3 / 4, (2 / 4) * (3 / 4) + (2 / 4) * (1 / 4)

    assert set(agreement) == {"coercive_tone", "pooled"}
    assert agreement["coercive_tone"][0] == pytest.approx((observed - expected) / (1 - expected))
    assert agreement["pooled"][3] == 4


def test_the_report_counts_heldout_looks_and_shows_the_latest():
    clean = as_record([evaluate_criterion("coercive_tone", [("pass", "pass")])])
    found = as_record([evaluate_criterion("coercive_tone", [("fail", "fail"), ("pass", "pass")])])
    when = datetime(2027, 2, 1, 9, tzinfo=UTC)
    evals = [
        HeldoutEval("j1", "h1", "judge", clean, when),
        HeldoutEval("j2", "h2", "judge", found, when),
    ]

    text = render_judge(evals, FIRST, SECOND)

    assert "evaluated 2 times" in text and "- 2027-02-01 09:00 j1 (judge)" in text
    assert "## Latest: j2 (judge)" in text and "| coercive_tone | 1 | 1 | 1/1" in text
    assert "only 1 positives" in text and "- pooled: κ" in text


def test_an_empty_report_says_what_to_run():
    text = render_judge([], {}, {})

    assert "judge-eval --split heldout" in text and "label --round 2" in text
