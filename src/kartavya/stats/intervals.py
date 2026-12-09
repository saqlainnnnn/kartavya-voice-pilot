"""Confidence intervals for a proportion k/n."""

import math
from dataclasses import dataclass

from scipy.stats import beta, norm


@dataclass(frozen=True)
class Proportion:
    """k successes out of n, with a two-sided interval."""

    k: int
    n: int
    low: float
    high: float

    @property
    def point(self) -> float:
        return self.k / self.n


def _check(k: int, n: int) -> None:
    if n <= 0 or not 0 <= k <= n:
        msg = f"need 0 <= k <= n and n > 0 (k and n were {k} and {n})"
        raise ValueError(msg)


def wilson(k: int, n: int, alpha: float = 0.05) -> Proportion:
    """Wilson score interval: the default for every rate in the report."""
    _check(k, n)
    z = norm.ppf(1 - alpha / 2)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    # At k=0 or k=n the bound is exactly 0 or 1; the formula leaves float dust (5e-17).
    low = 0.0 if k == 0 else centre - half
    high = 1.0 if k == n else centre + half
    return Proportion(k, n, low, high)


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> Proportion:
    """Exact (conservative) binomial interval from beta quantiles."""
    _check(k, n)
    low = 0.0 if k == 0 else float(beta.ppf(alpha / 2, k, n - k + 1))
    high = 1.0 if k == n else float(beta.ppf(1 - alpha / 2, k + 1, n - k))
    return Proportion(k, n, low, high)


def zero_violation_upper(n: int, alpha: float = 0.05) -> float:
    """How high the true Violation rate could still be after n clean calls.

    The upper end of the two-sided Clopper-Pearson interval for 0/n, so it agrees
    with the interval printed beside it (n=30 gives about 0.116, not the one-sided 0.095).
    """
    return clopper_pearson(0, n, alpha).high
