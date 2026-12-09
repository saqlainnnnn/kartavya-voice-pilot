"""Comparing two arms on the same Seeds."""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.stats import binom


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the discordant counts.

    b: pairs where only arm A passed; c: pairs where only arm B passed.
    """
    if b < 0 or c < 0:
        msg = f"discordant counts must be non-negative (got {b}, {c})"
        raise ValueError(msg)
    return min(1.0, 2 * float(binom.cdf(min(b, c), b + c, 0.5)))


@dataclass(frozen=True)
class BootstrapResult:
    mean: float
    low: float
    high: float


def paired_bootstrap(
    diff: Sequence[float],
    clusters: Sequence[Hashable],
    n_boot: int,
    rng: np.random.Generator,
    alpha: float = 0.05,
) -> BootstrapResult:
    """Mean paired difference with a cluster bootstrap interval.

    Calls sharing a Persona are not independent, so whole Personas are resampled with
    replacement and the mean is taken over every call in the drawn Personas.
    """
    if len(diff) != len(clusters):
        msg = "diff and clusters need the same length"
        raise ValueError(msg)
    if not diff:
        msg = "need at least one paired difference"
        raise ValueError(msg)
    values = np.asarray(diff, dtype=float)
    labels = list(dict.fromkeys(clusters))
    position = {label: i for i, label in enumerate(labels)}
    member = np.array([position[c] for c in clusters])
    sums = np.bincount(member, weights=values, minlength=len(labels))
    counts = np.bincount(member, minlength=len(labels))
    draws = rng.integers(0, len(labels), size=(n_boot, len(labels)))
    means = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    low, high = np.quantile(means, [alpha / 2, 1 - alpha / 2])
    return BootstrapResult(float(values.mean()), float(low), float(high))
