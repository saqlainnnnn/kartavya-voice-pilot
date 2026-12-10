"""The full `kartavya` command: the vendor-side commands plus `seed` and `call`.

`seed --demo` and `call --fake` run the Loan System in process; `seed --set` talks to the
served one (D49)."""

from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from kartavya.cli import DEFAULT_SCRIPTS_DIR, app, render_call
from kartavya.frozen import Frozen
from kartavya.seeds.generate import DEFAULT_START, generate_set
from kartavya.seeds.store import SeedSetConflict, store_set
from kartavya.served import LoanSystemUnavailable, served_loan_connection
from kartavya.settings import VendorSettings
from kartavya.tools.client import LoanApiError
from kartavya_demo import conversation
from kartavya_demo.wiring import (
    LOG_PATH,
    Seeding,
    eval_repo,
    in_process_loan_system,
    play_demo,
    seed_demo,
)

__all__ = ["app"]

DEMO_SCRIPT = DEFAULT_SCRIPTS_DIR / "v0.yaml"


def _refuse(message: str) -> None:
    typer.echo(message, err=True)
    raise typer.Exit(2)


@app.command()
def seed(
    demo: Annotated[bool, typer.Option("--demo", help="Seed the demo Borrower.")] = False,
    set_name: Annotated[
        str | None, typer.Option("--set", help="Generate this seed set, e.g. pilot.")
    ] = None,
    count: Annotated[int, typer.Option(help="How many seeds in the set.")] = 30,
    faker_seed: Annotated[int, typer.Option(help="Same value, same set.")] = 1,
    start: Annotated[
        str, typer.Option(help="First day Simulated Now may fall on (4 weeks from it).")
    ] = DEFAULT_START.isoformat(),
) -> None:
    """Create Seeds: the demo (in process), or a generated set against the served Loan System."""
    if demo == (set_name is not None):
        _refuse("Pass either --demo or --set <name>.")
    if demo:
        with in_process_loan_system() as loan, eval_repo() as repo:
            typer.echo(seed_demo(loan, repo))
        return
    assert set_name is not None
    try:
        generated = generate_set(
            set_name, count, faker_seed, Frozen.load().seeds, date.fromisoformat(start)
        )
        with served_loan_connection(VendorSettings()) as loan, eval_repo() as repo:
            report = store_set(generated, loan, repo)
    except (ValueError, LoanSystemUnavailable, SeedSetConflict, LoanApiError) as exc:
        _refuse(str(exc))
    typer.echo(report.summary(set_name))


@app.command()
def call(
    seed: Annotated[str, typer.Option(help="The Seed to call.")],
    fake: Annotated[bool, typer.Option("--fake", help="Use the scripted fake model.")] = False,
    enforce: Annotated[
        bool, typer.Option("--enforce", help="Grounding in Enforce Mode instead of log-only.")
    ] = False,
    script: Annotated[Path, typer.Option(help="The Script to run.")] = DEMO_SCRIPT,
) -> None:
    """Play one Call end to end, store it in a dev Run, grade it and print it."""
    if not fake:
        _refuse("Phase 0 has no real model providers yet: pass --fake.")
    if seed != conversation.SEED_ID:
        _refuse(f"The fake model only plays the demo seed, not {seed!r}.")
    with in_process_loan_system() as loan, eval_repo() as repo:
        seeding = seed_demo(loan, repo)
        if seeding is not Seeding.EXISTS:
            typer.echo(f"{seeding}\n")
        record = play_demo(loan, repo, script, "enforce" if enforce else "log_only")
        typer.echo(render_call(repo.load_call(record.id), repo.grader_results(record.id)))
    typer.echo(f"\nLoan System audit log: {LOG_PATH}")
