"""A connection to the Loan System served separately (`loan-system serve`), as real runs and
seeding use it (D49). Only the phase 0 demo runs the Loan System in process."""

from collections.abc import Iterator
from contextlib import contextmanager

import httpx

from kartavya.settings import VendorSettings
from kartavya.tools.client import LoanConnection

TIMEOUT_S = 30.0


class LoanSystemUnavailable(RuntimeError):
    pass


@contextmanager
def served_loan_connection(settings: VendorSettings) -> Iterator[LoanConnection]:
    runner_key = settings.loan_runner_key.get_secret_value() if settings.loan_runner_key else ""
    agent_key = settings.loan_agent_key.get_secret_value() if settings.loan_agent_key else ""
    if not runner_key:
        raise LoanSystemUnavailable("LOAN_RUNNER_KEY is not set (see .env.example).")
    with httpx.Client(base_url=settings.loan_system_url, timeout=TIMEOUT_S) as http:
        try:
            http.get("/health").raise_for_status()
        except httpx.HTTPError as exc:
            raise LoanSystemUnavailable(
                f"The Loan System isn't reachable at {settings.loan_system_url} ({exc}). "
                "Start it with `loan-system serve` (Simulation Mode on)."
            ) from exc
        yield LoanConnection(http, runner_key=runner_key, agent_key=agent_key)
