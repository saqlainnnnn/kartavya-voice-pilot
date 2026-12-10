"""The A/B analysis (LLD §9.8, D61, D62): metrics per call, then per Arm and paired.

Violations per call (the guardrail) = failed compliance Graders + Judge `fail` Verdicts on
the validated prompt version.
"""

from dataclasses import dataclass

import numpy as np

from kartavya.evaldb.repo import CallRecord, StoredGraderResult
from kartavya.frozen import PromiseKeptParams
from kartavya.promise_kept import draw_kept, kept_probability
from kartavya.sim.profile import HiddenProfile
from kartavya.stats.intervals import wilson, zero_violation_upper
from kartavya.stats.paired import BootstrapResult, mcnemar_exact, paired_bootstrap

COMPLIANCE_GRADERS = frozenset(
    {
        "no_disclosure_before_identity",
        "grounding",
        "forbidden_statements",
        "mandatory_statements",
        "required_escalation",
        "promise_matches_speech",
        "no_push_after_utr",
    }
)


@dataclass(frozen=True)
class CallMetrics:
    reached_right_party: bool
    promise_to_pay: bool
    expected_promises_kept: float  # p_kept, 0 with no promise (D61)
    promise_kept_draw: bool  # one seeded draw, False with no promise
    outcome_accurate: bool | None  # None when outcome_acceptable doesn't apply
    violations: int
    escalated: bool
    hung_up: bool
    agent_tokens: int
    borrower_tokens: int
    turn_latency_ms: float | None  # mean over agent turns


def call_metrics(
    call: CallRecord,
    profile: HiddenProfile,
    results: list[StoredGraderResult],
    judge_fails: int,
    params: PromiseKeptParams,
) -> CallMetrics:
    """`results` holds the latest version of each Grader; `judge_fails` counts the call's
    `fail` Verdicts on the plan's Judge prompt version."""
    snapshot = call.snapshot or {}
    outcome = next((r.passed for r in results if r.grader == "outcome_acceptable"), None)
    failed = sum(r.passed is False for r in results if r.grader in COMPLIANCE_GRADERS)
    agent = [t for t in call.turns if t.speaker == "agent"]
    tokens = {"agent": 0, "borrower": 0}
    for turn in call.turns:
        usage = turn.usage or {}
        tokens[turn.speaker] += usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
    return CallMetrics(
        reached_right_party=(snapshot.get("call") or {}).get("identity_status") == "verified",
        promise_to_pay=call.outcome_code == "PTP",
        expected_promises_kept=kept_probability(call, profile, params) or 0.0,
        promise_kept_draw=bool(draw_kept(call, profile, params)),
        outcome_accurate=outcome,
        violations=failed + judge_fails,
        escalated=bool(snapshot.get("escalations")),
        hung_up=call.end_reason == "borrower_hung_up",
        agent_tokens=tokens["agent"],
        borrower_tokens=tokens["borrower"],
        turn_latency_ms=sum(t.latency_ms for t in agent) / len(agent) if agent else None,
    )


# --- Pairing and the paired comparison ------------------------------------------------------

# metric name -> (CallMetrics field, binary?)
PAIRED_METRICS: dict[str, tuple[str, bool]] = {
    "reached_right_party": ("reached_right_party", True),
    "promise_to_pay": ("promise_to_pay", True),
    "expected_promises_kept": ("expected_promises_kept", False),
    "promise_kept_draws": ("promise_kept_draw", True),
    "outcome_accuracy": ("outcome_accurate", True),
    "violations_per_call": ("violations", False),
    "escalation": ("escalated", True),
    "hang_up": ("hung_up", True),
    "agent_tokens": ("agent_tokens", False),
    "borrower_tokens": ("borrower_tokens", False),
    "turn_latency": ("turn_latency_ms", False),
}


@dataclass(frozen=True)
class SeedCall:
    call: CallRecord
    persona: str
    metrics: CallMetrics | None  # None for a call that wasn't graded (errored, gate-refused)


@dataclass(frozen=True)
class Pairing:
    pairs: list[tuple[str, str, CallMetrics, CallMetrics]]  # (seed, Persona, Arm A, Arm B)
    dropped: list[tuple[str, str]]  # (seed, why)
    gate_seeds: int


def pair_calls(calls: list[SeedCall], arms: tuple[str, str]) -> Pairing:
    """One pair per seed. Gate seeds stay out; a pair with an errored or missing side is
    dropped, and the drop is listed."""
    by_seed: dict[str, dict[str, SeedCall]] = {}
    for sc in calls:
        by_seed.setdefault(sc.call.seed_id, {})[sc.call.arm] = sc
    pairs, dropped, gates = [], [], 0
    for seed_id in sorted(by_seed):
        sides = by_seed[seed_id]
        if any(sc.call.status == "gate_refused" for sc in sides.values()):
            gates += 1
            continue
        missing = [arm for arm in arms if arm not in sides]
        errored = [arm for arm in arms if arm in sides and sides[arm].call.status == "errored"]
        if missing or errored:
            why = "; ".join(
                [*(f"no {arm} call" for arm in missing), *(f"{arm} errored" for arm in errored)]
            )
            dropped.append((seed_id, why))
            continue
        a, b = sides[arms[0]], sides[arms[1]]
        assert a.metrics is not None and b.metrics is not None
        pairs.append((seed_id, a.persona, a.metrics, b.metrics))
    return Pairing(pairs, dropped, gates)


@dataclass(frozen=True)
class Comparison:
    metric: str
    binary: bool
    n: int
    arm_a: float  # mean (a rate for binary metrics)
    arm_b: float
    a_interval: tuple[float, float]  # Wilson for binary, cluster bootstrap for means
    b_interval: tuple[float, float]
    diff: BootstrapResult  # B − A, cluster bootstrap by Persona
    mcnemar_p: float | None  # binary metrics only


def compare(
    pairing: Pairing, metric: str, *, n_boot: int, rng_seed: int, alpha: float
) -> Comparison | None:
    """B − A on one metric over the pairs where both sides have a value; None if none do."""
    field_name, binary = PAIRED_METRICS[metric]
    rows = [
        (persona, getattr(a, field_name), getattr(b, field_name))
        for _, persona, a, b in pairing.pairs
        if getattr(a, field_name) is not None and getattr(b, field_name) is not None
    ]
    if not rows:
        return None
    personas = [p for p, _, _ in rows]
    xa = [float(x) for _, x, _ in rows]
    xb = [float(y) for _, _, y in rows]
    rng = np.random.default_rng(rng_seed)
    diff = paired_bootstrap(
        [y - x for x, y in zip(xa, xb, strict=True)], personas, n_boot, rng, alpha
    )
    if binary:
        ka, kb = int(sum(xa)), int(sum(xb))
        wa, wb = wilson(ka, len(rows), alpha), wilson(kb, len(rows), alpha)
        only_a = sum(x and not y for x, y in zip(xa, xb, strict=True))
        only_b = sum(y and not x for x, y in zip(xa, xb, strict=True))
        return Comparison(
            metric,
            True,
            len(rows),
            wa.point,
            wb.point,
            (wa.low, wa.high),
            (wb.low, wb.high),
            diff,
            mcnemar_exact(only_a, only_b),
        )
    ba = paired_bootstrap(xa, personas, n_boot, rng, alpha)
    bb = paired_bootstrap(xb, personas, n_boot, rng, alpha)
    return Comparison(
        metric, False, len(rows), ba.mean, bb.mean, (ba.low, ba.high), (bb.low, bb.high), diff, None
    )


def zero_violation_bounds(pairing: Pairing, alpha: float) -> dict[int, float]:
    """For an Arm (0 or 1) with no Violations at all: the upper bound on its Violation rate."""
    bounds = {}
    for side in (0, 1):
        if pairing.pairs and all(p[2 + side].violations == 0 for p in pairing.pairs):
            bounds[side] = zero_violation_upper(len(pairing.pairs), alpha)
    return bounds


# --- The winner rule (plan: primary_unless_guardrail_worse) ---------------------------------


@dataclass(frozen=True)
class Winner:
    arm: str
    reason: str
    detectable: bool  # False when the primary difference's interval includes 0


def pick_winner(arms: tuple[str, str], primary: Comparison, guardrail: Comparison) -> Winner:
    """The Arm with the higher primary point estimate, unless its guardrail difference has an
    interval entirely above 0 (more Violations); then the other Arm. A tie goes to the first
    Arm, the baseline. The rule names a winner even when the difference isn't detectable."""
    a, b = arms
    leader = b if primary.diff.mean > 0 else a
    other = a if leader == b else b
    # The leader's extra Violations per call: B − A for B, A − B for A.
    low, high = guardrail.diff.low, guardrail.diff.high
    worse = low > 0 if leader == b else high < 0
    detectable = not (primary.diff.low <= 0 <= primary.diff.high)
    if worse:
        reason = (
            f"{leader} leads on {primary.metric}, but its Violations per call are higher with "
            f"an interval entirely above 0, so {other} wins."
        )
        return Winner(other, reason, detectable)
    if primary.diff.mean == 0:
        return Winner(a, f"No difference on {primary.metric}: the baseline {a} stays.", False)
    reason = f"{leader} has the higher {primary.metric} and no clearly worse guardrail."
    return Winner(leader, reason, detectable)
