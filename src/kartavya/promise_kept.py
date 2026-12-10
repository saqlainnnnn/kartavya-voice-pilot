"""The Promise-Kept Model (LLD §8.6, spec "Promise-Kept Model").

Whether a recorded Promise to Pay would be kept, decided by a rule fixed before any Run:

- P(kept) = `before_cash_date` if the promise date is before the Cash Date, or there is none;
- otherwise `high_willingness` or `low_willingness`, by the Hidden Profile's Willingness;
- times `push_factor` for each Push before the promise.

Implemented and frozen in phase 1; first used in phase 2's analysis.
"""

from datetime import date
from typing import Literal

from kartavya.frozen import PromiseKeptParams


def p_kept(
    promise_date: date,
    cash_date: date | None,
    willingness: Literal["high", "low"],
    pushes_before_promise: int,
    params: PromiseKeptParams,
) -> float:
    if pushes_before_promise < 0:
        raise ValueError("pushes_before_promise can't be negative")
    if cash_date is None or promise_date < cash_date:
        base = params.before_cash_date
    elif willingness == "high":
        base = params.high_willingness
    else:
        base = params.low_willingness
    return base * params.push_factor**pushes_before_promise
