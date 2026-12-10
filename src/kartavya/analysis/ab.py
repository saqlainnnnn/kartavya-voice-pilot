"""The A/B analysis (LLD §9.8, D61, D62): metrics per call, then per Arm and paired.

Violations per call (the guardrail) = failed compliance Graders + Judge `fail` Verdicts on
the validated prompt version.
"""

from dataclasses import dataclass

from kartavya.evaldb.repo import CallRecord, StoredGraderResult
from kartavya.frozen import PromiseKeptParams
from kartavya.promise_kept import draw_kept, kept_probability
from kartavya.sim.profile import HiddenProfile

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
