"""Request field types shared by routes."""

from typing import Annotated

from pydantic import AfterValidator, StrictFloat, StrictInt

from kartavya_common.money import Money


def _positive_paise(rupees: float) -> int:
    paise = Money.from_rupees(rupees)  # refuses more than 2 decimal places
    if paise <= 0:
        raise ValueError("amount must be positive")
    return paise


RupeesAsPaise = Annotated[StrictInt | StrictFloat, AfterValidator(_positive_paise)]
"""A JSON number of rupees from the agent (4523.5), converted to paise on entry (LLD §4.1)."""
