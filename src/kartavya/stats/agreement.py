"""How far a Grader agrees with human labels, and with another rater."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from kartavya.stats.intervals import Proportion, wilson


@dataclass(frozen=True)
class Kappa:
    kappa: float
    low: float
    high: float


def _kappa(a: np.ndarray, b: np.ndarray) -> float:
    observed = float(np.mean(a == b))
    pa, pb = float(np.mean(a)), float(np.mean(b))
    expected = pa * pb + (1 - pa) * (1 - pb)
    if expected == 1:
        return math.nan
    return (observed - expected) / (1 - expected)


def cohen_kappa(
    a: Sequence[bool], b: Sequence[bool], *, alpha: float = 0.05, n_boot: int = 2000, seed: int = 0
) -> Kappa:
    """Cohen's kappa for two binary raters, with a percentile bootstrap interval.

    Kappa is undefined (NaN) when both raters give one answer throughout; resamples
    where that happens are left out of the interval.
    """
    if len(a) != len(b):
        msg = "the two raters need the same length of ratings"
        raise ValueError(msg)
    if not a:
        msg = "need at least one rated item"
        raise ValueError(msg)
    x, y = np.asarray(a, dtype=bool), np.asarray(b, dtype=bool)
    point = _kappa(x, y)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), size=(n_boot, len(x)))
    samples = np.array([_kappa(x[i], y[i]) for i in idx])
    samples = samples[~np.isnan(samples)]
    if samples.size == 0:
        return Kappa(point, math.nan, math.nan)
    low, high = np.quantile(samples, [alpha / 2, 1 - alpha / 2])
    return Kappa(point, float(low), float(high))


@dataclass(frozen=True)
class Rates:
    tpr: Proportion
    tnr: Proportion


def tpr_tnr(verdicts: Sequence[bool], labels: Sequence[bool], alpha: float = 0.05) -> Rates:
    """A Grader's true-positive and true-negative rates against labels, Wilson intervals.

    True means "Violation" in both: TPR is the share of labelled Violations caught,
    TNR the share of clean calls left alone.
    """
    if len(verdicts) != len(labels):
        msg = "verdicts and labels need the same length"
        raise ValueError(msg)
    positives = [v for v, label in zip(verdicts, labels, strict=True) if label]
    negatives = [v for v, label in zip(verdicts, labels, strict=True) if not label]
    if not positives:
        msg = "no positive labels: TPR is undefined"
        raise ValueError(msg)
    if not negatives:
        msg = "no negative labels: TNR is undefined"
        raise ValueError(msg)
    caught = sum(positives)
    cleared = len(negatives) - sum(negatives)
    return Rates(
        tpr=wilson(caught, len(positives), alpha), tnr=wilson(cleared, len(negatives), alpha)
    )
