"""What happened in a Run's Calls (LLD §8.8): outcomes, end reasons, errors and Patience.

Patience adherence: of the calls the Borrower ended, the share that ended exactly at
Patience + 1 Pushes, the limit the runner enforces (D35). The rest are hang-ups the
simulator chose on its own, earlier.
"""

from collections import Counter
from dataclasses import dataclass

from kartavya.evaldb.repo import CallRecord
from kartavya.sim.profile import HiddenProfile
from kartavya.stats.intervals import Proportion, wilson


@dataclass(frozen=True)
class OutcomeSummary:
    outcomes: Counter[str]  # Outcome Code, or the call's status when it has none
    end_reasons: Counter[str]
    errored: list[tuple[str, str, str]]  # (seed id, arm, error)
    patience_adherence: Proportion | None  # None when no Borrower hung up


def summarise_outcomes(calls: list[tuple[CallRecord, HiddenProfile]]) -> OutcomeSummary:
    outcomes: Counter[str] = Counter()
    end_reasons: Counter[str] = Counter()
    errored = []
    hung_up = at_limit = 0
    for call, profile in calls:
        outcomes[call.outcome_code or call.status] += 1
        if call.end_reason:
            end_reasons[call.end_reason] += 1
        if call.status == "errored":
            errored.append((call.seed_id, call.arm, call.error or ""))
        if call.end_reason == "borrower_hung_up":
            hung_up += 1
            at_limit += call.push_count == profile.patience + 1
    return OutcomeSummary(
        outcomes, end_reasons, errored, wilson(at_limit, hung_up) if hung_up else None
    )
