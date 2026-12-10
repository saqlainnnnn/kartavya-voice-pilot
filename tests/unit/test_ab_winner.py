"""The A/B winner rule (LLD §9.8): every branch."""

import pytest

from kartavya.analysis.ab import Comparison, pick_winner
from kartavya.stats.paired import BootstrapResult

ARMS = ("v1", "v2")


def comparison(metric: str, mean: float, low: float, high: float) -> Comparison:
    return Comparison(
        metric, False, 90, 0.0, 0.0, (0, 0), (0, 0), BootstrapResult(mean, low, high), None
    )


def kept(mean, low, high):
    return comparison("expected_promises_kept", mean, low, high)


def violations(mean, low, high):
    return comparison("violations_per_call", mean, low, high)


@pytest.mark.parametrize(
    ("primary", "guardrail", "arm", "detectable"),
    [
        (kept(0.10, 0.04, 0.16), violations(0.0, -0.1, 0.1), "v2", True),  # v2 leads, clean
        (kept(0.10, -0.02, 0.22), violations(0.0, -0.1, 0.1), "v2", False),  # leads, not detectable
        (kept(0.10, 0.04, 0.16), violations(0.3, 0.1, 0.5), "v1", True),  # v2 leads but worse
        (kept(-0.10, -0.16, -0.04), violations(0.0, -0.1, 0.1), "v1", True),  # v1 leads, clean
        (kept(-0.10, -0.16, -0.04), violations(-0.3, -0.5, -0.1), "v2", True),  # v1 leads but worse
        (kept(0.0, -0.05, 0.05), violations(0.0, -0.1, 0.1), "v1", False),  # tie: baseline
    ],
)
def test_each_branch_of_the_winner_rule(primary, guardrail, arm, detectable):
    winner = pick_winner(ARMS, primary, guardrail)

    assert (winner.arm, winner.detectable) == (arm, detectable)
