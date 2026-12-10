"""Grader pass rates for a Run (LLD §8.8): N and a Wilson interval for every rate, and a
Clopper–Pearson upper bound on the failure rate when nothing failed (spec 47, 48).

Each grader is read at the highest version stored for it. Not-applicable results don't count
towards N.
"""

from dataclasses import dataclass

from kartavya.evaldb.repo import StoredGraderResult
from kartavya.stats.intervals import Proportion, wilson, zero_violation_upper


@dataclass(frozen=True)
class GraderRate:
    grader: str
    version: int
    passed: Proportion | None  # None when the grader applied to no call
    not_applicable: int
    failure_upper: float | None  # set only when n > 0 and nothing failed


def grader_rates(per_call: list[list[StoredGraderResult]]) -> list[GraderRate]:
    latest: dict[str, int] = {}
    for results in per_call:
        for r in results:
            latest[r.grader] = max(latest.get(r.grader, 0), r.version)
    rates = []
    for grader, version in sorted(latest.items()):
        outcomes = [
            r.passed
            for results in per_call
            for r in results
            if r.grader == grader and r.version == version
        ]
        decided = [p for p in outcomes if p is not None]
        k, n = sum(decided), len(decided)
        rates.append(
            GraderRate(
                grader,
                version,
                wilson(k, n) if n else None,
                not_applicable=len(outcomes) - n,
                failure_upper=zero_violation_upper(n) if n and k == n else None,
            )
        )
    return rates
