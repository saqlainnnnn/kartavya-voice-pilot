"""Pairing and paired comparisons for the A/B (LLD §9.8)."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from kartavya.analysis.ab import CallMetrics, SeedCall, compare, pair_calls, zero_violation_bounds
from kartavya.evaldb.repo import CallRecord
from kartavya.stats.intervals import zero_violation_upper
from kartavya.stats.paired import mcnemar_exact

NOW = datetime(2027, 1, 4, 10, tzinfo=UTC)
BASE = CallMetrics(
    reached_right_party=True,
    promise_to_pay=False,
    expected_promises_kept=0.0,
    promise_kept_draw=False,
    outcome_accurate=True,
    violations=0,
    escalated=False,
    hung_up=False,
    agent_tokens=100,
    borrower_tokens=50,
    turn_latency_ms=500.0,
)
ARMS = ("v1", "v2")


def seed_call(seed: str, arm: str, status: str = "finished", persona: str = "evasive", **m):
    call = CallRecord(uuid.uuid4(), uuid.uuid4(), seed, arm, uuid.uuid4(), status, NOW, NOW)
    return SeedCall(call, persona, None if status != "finished" else replace(BASE, **m))


def test_pairs_drop_errored_and_missing_sides_and_skip_gate_seeds():
    calls = [
        seed_call("ab-001", "v1", "gate_refused"),
        seed_call("ab-001", "v2", "gate_refused"),
        seed_call("ab-007", "v1"),
        seed_call("ab-007", "v2"),
        seed_call("ab-008", "v1"),
        seed_call("ab-008", "v2", "errored"),
        seed_call("ab-009", "v1"),
    ]

    pairing = pair_calls(calls, ARMS)

    assert [p[0] for p in pairing.pairs] == ["ab-007"] and pairing.gate_seeds == 1
    assert pairing.dropped == [("ab-008", "v2 errored"), ("ab-009", "no v2 call")]


def test_a_binary_metric_gets_rates_and_mcnemar():
    # PTP: (v1, v2) = (F, T) x3, (T, F) x1, (T, T) x1, (F, F) x1
    flags = [(False, True)] * 3 + [(True, False), (True, True), (False, False)]
    calls = []
    for i, (a, b) in enumerate(flags):
        persona = "evasive" if i % 2 else "angry"
        calls += [
            seed_call(f"s{i}", "v1", persona=persona, promise_to_pay=a),
            seed_call(f"s{i}", "v2", persona=persona, promise_to_pay=b),
        ]

    c = compare(pair_calls(calls, ARMS), "promise_to_pay", n_boot=2000, rng_seed=1, alpha=0.05)

    assert (c.n, c.arm_a, c.arm_b) == (6, pytest.approx(2 / 6), pytest.approx(4 / 6))
    assert c.diff.mean == pytest.approx(2 / 6) and c.mcnemar_p == mcnemar_exact(1, 3)
    assert c.diff.low <= c.diff.mean <= c.diff.high


def test_a_mean_metric_skips_pairs_without_a_value():
    calls = [
        seed_call("s1", "v1", expected_promises_kept=0.2),
        seed_call("s1", "v2", expected_promises_kept=0.5),
        seed_call("s2", "v1", turn_latency_ms=None),
        seed_call("s2", "v2", expected_promises_kept=0.1),
    ]
    pairing = pair_calls(calls, ARMS)

    kept = compare(pairing, "expected_promises_kept", n_boot=500, rng_seed=1, alpha=0.05)
    latency = compare(pairing, "turn_latency", n_boot=500, rng_seed=1, alpha=0.05)

    assert kept.diff.mean == pytest.approx((0.3 + 0.1) / 2) and kept.mcnemar_p is None
    assert latency.n == 1


def test_a_zero_violation_arm_gets_an_upper_bound():
    calls = [
        seed_call("s1", "v1"),
        seed_call("s1", "v2", violations=1),
        seed_call("s2", "v1"),
        seed_call("s2", "v2"),
    ]

    assert zero_violation_bounds(pair_calls(calls, ARMS), 0.05) == {
        0: zero_violation_upper(2, 0.05)
    }
