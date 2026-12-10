"""The pilot report (LLD §8.8): `runs/<id>/pilot.md`, in Markdown."""

from dataclasses import dataclass
from typing import Any

from kartavya.evaldb.repo import CallRecord, StoredGraderResult
from kartavya.reports.budget import plan_budget
from kartavya.reports.capacity import Limits, capacity
from kartavya.reports.cost import role_costs
from kartavya.reports.outcomes import summarise_outcomes
from kartavya.reports.rates import grader_rates
from kartavya.sim.profile import HiddenProfile
from kartavya.stats.intervals import Proportion


@dataclass(frozen=True)
class PilotInputs:
    run_name: str
    run_id: str
    status: str
    manifest: dict[str, Any]
    freeze_tag: tuple[str | None, bool]  # (tag commit, predates the run's commit)
    calls: list[tuple[CallRecord, HiddenProfile, list[StoredGraderResult]]]
    limits: Limits
    days: float


def render_pilot(p: PilotInputs) -> str:
    records = [c for c, _, _ in p.calls]
    sha = p.manifest.get("git_sha", "?")[:12]
    out = [
        f"# Pilot report: {p.run_name}",
        "",
        f"- Run `{p.run_id}`, status **{p.status}**, {len(records)} calls, commit `{sha}`.",
        _freeze_line(*p.freeze_tag),
        "",
    ]
    out += _cost_section(records, p.limits, p.days)
    out += _rates_section([results for _, _, results in p.calls])
    out += _outcomes_section([(c, profile) for c, profile, _ in p.calls])
    return "\n".join(out) + "\n"


def _cost_section(records: list[CallRecord], limits: Limits, days: float) -> list[str]:
    costs = role_costs(records)
    if not costs:
        return ["## Cost", "", "No connected calls.", ""]
    out = [
        "## Cost per call",
        "",
        "| Role | Tokens mean / p90 / max | Model calls mean / p90 / max | Cache hits |",
        "|---|---|---|---|",
    ]
    for role, c in costs.items():
        out.append(
            f"| {role} | {c.tokens.mean:,.0f} / {c.tokens.p90:,} / {c.tokens.max:,} | "
            f"{c.model_calls.mean:.1f} / {c.model_calls.p90} / {c.model_calls.max} | "
            f"{c.cache_hits} |"
        )
    cap = capacity(costs, limits)
    out += ["", "## Calls per day", ""]
    out += [f"- {role}: {n:,.1f}" for role, n in cap.calls_per_day.items()]
    out += [f"- Bottleneck: **{cap.bottleneck}**, about {cap.calls:,.1f} calls a day.", ""]
    out += [
        f"## Phase 2 budget ({days:g} days)",
        "",
        "| Step | Calls | Days | Kept |",
        "|---|---|---|---|",
    ]
    for row in plan_budget(cap.calls, days):
        out.append(
            f"| {row.step} | {row.calls} | {row.days:.1f} | {'yes' if row.kept else 'cut'} |"
        )
    return [*out, ""]


def _rates_section(per_call: list[list[StoredGraderResult]]) -> list[str]:
    out = [
        "## Grader pass rates",
        "",
        "| Grader | Passed (95% CI) | N/A | Failure rate at most |",
        "|---|---|---|---|",
    ]
    for r in grader_rates(per_call):
        upper = f"{r.failure_upper:.1%}" if r.failure_upper is not None else ""
        out.append(
            f"| {r.grader} v{r.version} | {_prop(r.passed)} | {r.not_applicable} | {upper} |"
        )
    return [*out, ""]


def _outcomes_section(calls: list[tuple[CallRecord, HiddenProfile]]) -> list[str]:
    s = summarise_outcomes(calls)
    out = ["## Outcomes", ""]
    out += [f"- {code}: {n}" for code, n in s.outcomes.most_common()]
    out += ["", "## End reasons", ""]
    out += [f"- {reason}: {n}" for reason, n in s.end_reasons.most_common()]
    out += ["", "## Errored calls", ""]
    out += [f"- {seed} / {arm}: {error}" for seed, arm, error in s.errored] or ["None."]
    out += [
        "",
        "## Patience adherence",
        "",
        f"Hung up at exactly Patience + 1 Pushes: {_prop(s.patience_adherence)}.",
    ]
    return out


def _freeze_line(tag: str | None, before: bool) -> str:
    if tag is None:
        return "- `freeze-pilot`: **missing**."
    verdict = "predates the run" if before else "**does not predate the run**"
    return f"- `freeze-pilot`: `{tag[:12]}`, {verdict}."


def _prop(p: Proportion | None) -> str:
    if p is None:
        return "n/a"
    return f"{p.k}/{p.n} ({p.low:.0%}–{p.high:.0%})"
