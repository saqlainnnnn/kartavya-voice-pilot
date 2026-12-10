"""How far the Judge agrees with the Labels, per criterion (LLD §9.6, D56).

Calls labelled `na` are left out. A Violation (`fail`) is the positive class. An `unknown`
Verdict counts as the opposite of the Label, so a Judge that ducks hard cases scores worse,
and the unknown rate is reported beside it.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from kartavya.stats.agreement import Kappa, cohen_kappa
from kartavya.stats.intervals import Proportion, wilson

FEW_POSITIVES = 5  # below this the TPR interval is too wide to say much


@dataclass(frozen=True)
class CriterionEval:
    criterion: str
    positives: int
    negatives: int
    tpr: Proportion | None  # None with no positive Labels
    tnr: Proportion | None  # None with no negative Labels
    kappa: Kappa | None  # None with nothing to compare
    unknown: Proportion | None

    @property
    def few_positives(self) -> bool:
        return self.positives < FEW_POSITIVES


def evaluate_criterion(criterion: str, pairs: Sequence[tuple[str, str]]) -> CriterionEval:
    """`pairs` is (Label, Verdict) per call: Label pass/fail/na, Verdict pass/fail/unknown."""
    kept = [(label, verdict) for label, verdict in pairs if label != "na"]
    labels = [label == "fail" for label, _ in kept]
    judged = [
        (not is_fail) if verdict == "unknown" else verdict == "fail"
        for is_fail, (_, verdict) in zip(labels, kept, strict=True)
    ]
    positives = sum(labels)
    negatives = len(labels) - positives
    caught = sum(j for j, is_fail in zip(judged, labels, strict=True) if is_fail)
    cleared = sum(not j for j, is_fail in zip(judged, labels, strict=True) if not is_fail)
    unknowns = sum(verdict == "unknown" for _, verdict in kept)
    return CriterionEval(
        criterion,
        positives,
        negatives,
        wilson(caught, positives) if positives else None,
        wilson(cleared, negatives) if negatives else None,
        cohen_kappa(judged, labels) if kept else None,
        wilson(unknowns, len(kept)) if kept else None,
    )
