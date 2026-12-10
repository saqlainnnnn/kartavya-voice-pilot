"""`kartavya report ab --run <id>` (LLD §9.8): `runs/<id>/ab.md`, tables only (charts are phase 3)."""

from dataclasses import dataclass

from kartavya.analysis.ab import Comparison, Pairing, Winner
from kartavya.analysis.plan import Plan
from kartavya.stats.intervals import Proportion


@dataclass(frozen=True)
class AbInputs:
    run_name: str
    run_id: str
    plan: Plan
    pairing: Pairing
    comparisons: list[Comparison]  # primary first, then guardrail, then secondary
    zero_bounds: dict[int, float]  # Arm index -> upper bound on its Violation rate
    winner: Winner
    pushover: dict[str, Proportion]
    patience: dict[str, Proportion | None]
    script_diff: str


def render_ab(x: AbInputs) -> str:
    a, b = x.plan.arms
    lines = [
        f"# A/B report: {x.run_name}",
        "",
        (
            f"Run `{x.run_id}`, plan hash `{x.plan.content_hash[:12]}`, Judge prompt "
            f"{x.plan.judge_prompt}. {len(x.pairing.pairs)} pairs (plan: {x.plan.n}), "
            f"{len(x.pairing.dropped)} dropped, {x.pairing.gate_seeds} gate seeds kept out."
        ),
        "",
        "## Winner",
        "",
        f"**{x.winner.arm}**. {x.winner.reason}",
    ]
    if not x.winner.detectable:
        lines += ["", "No detectable difference on the primary metric: its interval includes 0."]
    lines += [
        "",
        "## Metrics",
        "",
        f"| Metric | N | {a} | {b} | {b} − {a} | McNemar p |",
        "|---|---|---|---|---|---|",
    ]
    roles = {x.plan.primary: " (primary)", x.plan.guardrail: " (guardrail)"}
    for c in x.comparisons:
        fmt = _pct if c.binary else _num
        lines.append(
            f"| {c.metric}{roles.get(c.metric, '')} | {c.n} | "
            f"{fmt(c.arm_a)} [{fmt(c.a_interval[0])}, {fmt(c.a_interval[1])}] | "
            f"{fmt(c.arm_b)} [{fmt(c.b_interval[0])}, {fmt(c.b_interval[1])}] | "
            f"{fmt(c.diff.mean)} [{fmt(c.diff.low)}, {fmt(c.diff.high)}] | "
            f"{'' if c.mcnemar_p is None else f'{c.mcnemar_p:.3f}'} |"
        )
    for side, bound in sorted(x.zero_bounds.items()):
        lines += ["", f"{x.plan.arms[side]} had no Violations: the rate is at most {bound:.3f}."]
    lines += ["", "## Simulator checks per Arm", "", "| Arm | Pushover Rate | Patience adherence |"]
    lines.append("|---|---|---|")
    for arm in x.plan.arms:
        lines.append(f"| {arm} | {_prop(x.pushover.get(arm))} | {_prop(x.patience.get(arm))} |")
    lines += ["", "## Dropped pairs", ""]
    lines += [f"- {seed}: {why}" for seed, why in x.pairing.dropped] or ["None."]
    lines += ["", f"## {a} → {b}", "", "```diff", x.script_diff.rstrip(), "```"]
    return "\n".join(lines) + "\n"


def _num(v: float) -> str:
    return f"{v:.3f}"


def _pct(v: float) -> str:
    return f"{v * 100:.1f}%"


def _prop(p: Proportion | None) -> str:
    return "n/a" if p is None else f"{p.k}/{p.n} [{p.low:.2f}, {p.high:.2f}]"
