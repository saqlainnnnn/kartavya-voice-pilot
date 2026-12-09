"""The Loan System's command line: migrate its database and serve its API."""

from typing import Annotated

import typer
import uvicorn
from pydantic import ValidationError

from loan_system.app import create_app
from loan_system.db.migrate import upgrade
from loan_system.settings import LoanDatabaseSettings, LoanSettings

app = typer.Typer(help="Kartavya Finance's Loan System (simulated).")


@app.command()
def migrate() -> None:
    """Bring the loan database up to the latest schema (uses the owner role)."""
    upgrade(LoanDatabaseSettings().loan_owner_database_url)
    typer.echo("Loan database migrated.")


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Interface to bind.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.")] = 8000,
) -> None:
    """Serve the HTTP API. Needs LOAN_AGENT_KEY and LOAN_RUNNER_KEY (16+ characters each)."""
    try:
        settings = LoanSettings()
    except ValidationError as exc:
        missing = ", ".join(str(e["loc"][0]).upper() for e in exc.errors())
        typer.echo(f"Cannot start: set {missing} in the environment or .env.", err=True)
        raise typer.Exit(1) from None
    uvicorn.run(create_app(settings), host=host, port=port)
