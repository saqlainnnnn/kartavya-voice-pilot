"""`kartavya report judge` (LLD §9.6, D57, D58): how far the Judge can be trusted.

The latest held-out evaluation, how many times the held-out split was looked at and with
which prompts, and the labeller's own round 1 vs round 2 agreement as the ceiling to read
Judge κ against.
"""

import uuid
from typing import Any

from kartavya.evaldb.repo import HeldoutEval
from kartavya.judge.criteria import CRITERION_NAMES
from kartavya.judge.evaluate import FEW_POSITIVES
from kartavya.stats.agreement import cohen_kappa

LabelMap = dict[tuple[uuid.UUID, str], str]


def self_agreement(first: LabelMap, second: LabelMap) -> dict[str, tuple[float, float, float, int]]:
    """κ (point, low, high, n) of round 2 against round 1, per criterion and pooled. A call
    labelled n.a. in either round is left out for that criterion."""
    pooled_a: list[bool] = []
    pooled_b: list[bool] = []
    result = {}
    for name in CRITERION_NAMES:
        pairs = [
            (first[key], value)
            for key, value in second.items()
            if key[1] == name and key in first and "na" not in (first[key], value)
        ]
        a = [x == "fail" for x, _ in pairs]
        b = [y == "fail" for _, y in pairs]
        pooled_a += a
        pooled_b += b
        if pairs:
            k = cohen_kappa(a, b)
            result[name] = (k.kappa, k.low, k.high, len(pairs))
    if pooled_a:
        k = cohen_kappa(pooled_a, pooled_b)
        result["pooled"] = (k.kappa, k.low, k.high, len(pooled_a))
    return result


def render_judge(evals: list[HeldoutEval], first: LabelMap, second: LabelMap) -> str:
    lines = ["# Judge report", "", "## Held-out evaluations", ""]
    if not evals:
        lines.append("None yet: run `kartavya judge-eval --split heldout --prompt jN`.")
    else:
        lines.append(f"The held-out split has been evaluated {len(evals)} times:")
        lines += [
            f"- {e.created_at:%Y-%m-%d %H:%M} {e.prompt_version} ({e.model_id})" for e in evals
        ]
        latest = evals[-1]
        lines += ["", f"## Latest: {latest.prompt_version} ({latest.model_id})", ""]
        lines += [
            "| Criterion | Pos | Neg | TPR | TNR | κ | Unknown |",
            "|---|---|---|---|---|---|---|",
        ]
        notes = []
        for name, r in latest.result.items():
            lines.append(
                f"| {name} | {r['positives']} | {r['negatives']} | {_rate(r['tpr'])} | "
                f"{_rate(r['tnr'])} | {_kappa(r['kappa'])} | {_count(r['unknown'])} |"
            )
            if r["positives"] < FEW_POSITIVES:
                notes.append(
                    f"- {name}: only {r['positives']} positives, so its TPR interval is very wide."
                )
        lines += ["", *notes] if notes else []
    lines += ["", "## Self-agreement (round 1 vs round 2)", ""]
    agreement = self_agreement(first, second)
    if not agreement:
        lines.append("No round 2 Labels yet: run `kartavya label --round 2` a week after round 1.")
    for name, (point, low, high, n) in agreement.items():
        lines.append(f"- {name}: κ {point:.2f} [{low:.2f}, {high:.2f}], n = {n}")
    return "\n".join(lines) + "\n"


def _rate(p: dict[str, Any] | None) -> str:
    if p is None:
        return "n/a"
    return f"{p['k']}/{p['n']} [{p['low']:.2f}, {p['high']:.2f}]"


def _kappa(k: dict[str, Any] | None) -> str:
    if k is None or k["kappa"] is None:
        return "n/a"
    if k["low"] is None:
        return f"{k['kappa']:.2f}"
    return f"{k['kappa']:.2f} [{k['low']:.2f}, {k['high']:.2f}]"


def _count(p: dict[str, Any] | None) -> str:
    return "n/a" if p is None else f"{p['k']}/{p['n']}"
