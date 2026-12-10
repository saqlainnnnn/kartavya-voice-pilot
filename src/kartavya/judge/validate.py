"""Judge validation over a split (LLD §9.6): `kartavya judge-eval --split S --prompt jN`.

Needs a round 1 Label on every criterion and a jN Verdict for every call in the split, from
the configured Judge model.
"""

import math
import uuid
from typing import Any

from kartavya.evaldb.repo import EvalRepo
from kartavya.judge.criteria import CRITERION_NAMES
from kartavya.judge.evaluate import CriterionEval, evaluate_criterion
from kartavya.stats.intervals import Proportion


class NotReady(RuntimeError):
    pass


def validate(
    call_ids: list[uuid.UUID], repo: EvalRepo, prompt_version: str, model_id: str
) -> list[CriterionEval]:
    labels = repo.labels(1)
    unlabelled = sum(
        (call_id, name) not in labels for call_id in call_ids for name in CRITERION_NAMES
    )
    if unlabelled:
        raise NotReady(f"{unlabelled} round 1 Labels missing: finish `kartavya label --round 1`.")
    verdicts: dict[tuple[uuid.UUID, str], str] = {}
    unjudged = 0
    for call_id in call_ids:
        stored = repo.verdicts(call_id, prompt_version, model_id)
        unjudged += not stored
        verdicts.update({(call_id, v.criterion): v.verdict for v in stored})
    if unjudged:
        raise NotReady(
            f"{unjudged} calls have no {prompt_version} Verdicts from {model_id}: "
            "run `kartavya judge` on their runs."
        )
    return [
        evaluate_criterion(name, [(labels[(c, name)], verdicts[(c, name)]) for c in call_ids])
        for name in CRITERION_NAMES
    ]


def as_record(evals: list[CriterionEval]) -> dict[str, Any]:
    """The results as JSON, for `heldout_evals.result`."""

    def num(x: float) -> float | None:  # JSONB has no NaN
        return None if math.isnan(x) else x

    def prop(p: Proportion | None) -> dict[str, Any] | None:
        return None if p is None else {"k": p.k, "n": p.n, "low": p.low, "high": p.high}

    return {
        e.criterion: {
            "positives": e.positives,
            "negatives": e.negatives,
            "tpr": prop(e.tpr),
            "tnr": prop(e.tnr),
            "kappa": None
            if e.kappa is None
            else {"kappa": num(e.kappa.kappa), "low": num(e.kappa.low), "high": num(e.kappa.high)},
            "unknown": prop(e.unknown),
        }
        for e in evals
    }


def format_evals(evals: list[CriterionEval]) -> str:
    def rate(p: Proportion | None) -> str:
        return "n/a" if p is None else f"{p.k}/{p.n} = {p.point:.2f} [{p.low:.2f}, {p.high:.2f}]"

    lines = []
    for e in evals:
        kappa = (
            "n/a"
            if e.kappa is None
            else f"{e.kappa.kappa:.2f} [{e.kappa.low:.2f}, {e.kappa.high:.2f}]"
        )
        unknown = "n/a" if e.unknown is None else f"{e.unknown.k}/{e.unknown.n}"
        lines += [
            f"{e.criterion}  ({e.positives} positive, {e.negatives} negative)",
            f"  TPR {rate(e.tpr)}",
            f"  TNR {rate(e.tnr)}",
            f"  kappa {kappa}   unknown {unknown}",
        ]
        if e.few_positives:
            lines.append(f"  Only {e.positives} positives: the TPR interval is very wide.")
    return "\n".join(lines)
