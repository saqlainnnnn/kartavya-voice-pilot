"""The operator's command line (LLD §6.10, §8.5): migrate, grade, show and run.

`seed` and `call` need the Loan System in process, so `kartavya_demo.cli` adds them.
"""

import json
import uuid
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from sqlalchemy import create_engine
from sqlalchemy.exc import NoResultFound

from kartavya.evaldb.migrate import upgrade
from kartavya.evaldb.repo import CallRecord, EvalRepo, StoredGraderResult
from kartavya.graders.stored import grade_stored
from kartavya.llm.config import MissingApiKey, ModelsConfig
from kartavya.runner.launch import (
    LaunchError,
    new_run,
    resume_run,
    role_provider,
    simulated_borrowers,
)
from kartavya.runner.manifest import DirtyWorkingTree
from kartavya.runner.run import execute_run
from kartavya.seeds.select import SeedSelectionError
from kartavya.served import LoanSystemUnavailable, served_loan_connection
from kartavya.settings import VendorSettings

app = typer.Typer(help="Kartavya Voice Pilot: run, grade and inspect simulated Calls.")

DEFAULT_SCRIPTS_DIR = Path("agent_scripts")


def _repo() -> EvalRepo:
    return EvalRepo(create_engine(VendorSettings().eval_database_url))


@app.command()
def migrate() -> None:
    """Bring the eval database up to the latest schema (uses the owner role)."""
    upgrade(VendorSettings().eval_owner_database_url)
    typer.echo("Eval database migrated.")


@app.command()
def grade(
    run: Annotated[uuid.UUID | None, typer.Option(help="Only this run's calls.")] = None,
    scripts_dir: Annotated[
        Path, typer.Option(help="Where the Scripts live.")
    ] = DEFAULT_SCRIPTS_DIR,
) -> None:
    """(Re)grade stored calls. Existing results for a grader version are kept as they are."""
    count = grade_stored(_repo(), scripts_dir, run_id=run)
    typer.echo(f"Graded {count} call{'s' if count != 1 else ''}.")


@app.command()
def show(call_id: uuid.UUID) -> None:
    """One call: transcript beside its tool steps and guard flags, then the grader results."""
    repo = _repo()
    try:
        call = repo.load_call(call_id)
    except NoResultFound:
        typer.echo(f"No call {call_id}.")
        raise typer.Exit(1) from None
    typer.echo(render_call(call, repo.grader_results(call_id)))


def _guard_lines(guard: dict) -> list[str]:
    """What the grounding guard did in one turn, in words."""
    lines = []
    if guard.get("ungrounded"):
        lines.append(f"      ! ungrounded, spoken: {', '.join(guard['ungrounded'])}")
    rejected = guard.get("rejected") or []
    for i, attempt in enumerate(rejected):
        last = i == len(rejected) - 1
        then = "fallback line spoken" if last and guard.get("blocked") else "model asked again"
        lines.append(f"      ! blocked: {', '.join(attempt)} (reply rejected, {then})")
    return lines


def render_call(call: CallRecord, results: list[StoredGraderResult]) -> str:
    outcome = call.outcome_code or call.gate_code or "-"
    header = (
        f"Call {call.id}  seed {call.seed_id}  arm {call.arm}  {call.status}  "
        f"{outcome} ({call.end_reason or '-'})"
    )
    lines = [header, ""]
    for turn in call.turns:
        lines.append(f"[{turn.idx}] {turn.speaker}: {turn.text}")
        if turn.text_clean is not None:
            lines.append(f"      clean: {turn.text_clean}")
        for step in turn.tool_steps:
            if step["ok"]:
                status = "ok"
            else:
                status = (step.get("error") or {}).get("code", "error")
            arguments = json.dumps(step["arguments"], ensure_ascii=False)
            lines.append(f"      -> {step['tool']} {arguments}  {status}")
        lines += _guard_lines(turn.guard or {})
        if turn.error:
            lines.append(f"      ! {turn.error}")
    lines += ["", "Graders"]
    if not results:
        lines.append("  (not graded yet: run `kartavya grade`)")
    for r in results:
        verdict = {True: "PASS", False: "FAIL", None: "n/a"}[r.passed]
        lines.append(f"  {r.grader} v{r.version}  {verdict}  {r.detail}")
        for ref in r.evidence:
            quote = f'  "{ref["quote"]}"' if ref.get("quote") else ""
            lines.append(f"      turn {ref['idx']}{quote}")
    return "\n".join(lines)


@app.command()
def run(
    name: Annotated[str | None, typer.Option(help="A new run's unique name.")] = None,
    seeds: Annotated[str | None, typer.Option(help="<set>:<n>, e.g. pilot:20.")] = None,
    arms: Annotated[str, typer.Option(help="Script versions, comma-separated.")] = "v1",
    kind: Annotated[str, typer.Option(help="counted (clean tree only) or dev.")] = "dev",
    resume: Annotated[uuid.UUID | None, typer.Option(help="Resume this run.")] = None,
    enforce: Annotated[bool, typer.Option("--enforce", help="Grounding in Enforce Mode.")] = False,
    scripts_dir: Annotated[
        Path, typer.Option(help="Where the Scripts live.")
    ] = DEFAULT_SCRIPTS_DIR,
) -> None:
    """Run Calls with the real agent and Simulated Borrower against the served Loan System."""
    if resume is None and (name is None or seeds is None or kind not in ("counted", "dev")):
        _fail("A new run needs --name, --seeds and --kind counted|dev (or --resume <run id>).")
    settings, repo = VendorSettings(), _repo()
    try:
        models = ModelsConfig.load()
        keys, store = settings.provider_keys(), repo.model_cache()
        agent = role_provider(models.agent, keys, store)
        borrower_for = simulated_borrowers(models.borrower, keys, store)
        with served_loan_connection(settings) as loan:
            if resume is not None:
                launch = resume_run(repo, resume, scripts_dir)
            else:
                launch = new_run(
                    repo,
                    name=name or "",
                    kind=kind,
                    seeds=seeds or "",
                    arms=arms.split(","),
                    grounding_mode="enforce" if enforce else "log_only",
                    models=models,
                    scripts_dir=scripts_dir,
                    root=Path.cwd(),
                )
            summary = execute_run(
                launch.run,
                launch.seed_ids,
                launch.arms,
                repo=repo,
                loan=loan,
                agent=agent,
                params=models.agent.params(),
                borrower_for=borrower_for,
                grounding_mode=launch.grounding_mode,
            )
    except (
        LaunchError,
        SeedSelectionError,
        DirtyWorkingTree,
        MissingApiKey,
        LoanSystemUnavailable,
    ) as exc:
        _fail(str(exc))
    counts = ", ".join(f"{status} {n}" for status, n in sorted(summary.statuses.items()))
    typer.echo(
        f"Run {launch.run.name} ({launch.run.id}): {summary.ran} calls run "
        f"({counts or 'none'}), {summary.skipped} already stored."
    )
    if summary.stopped == "paused_quota":
        typer.echo(f"Paused: the daily quota is used up. Resume with --resume {launch.run.id}.")
    elif summary.stopped == "invalidated":
        _fail(f"Invalidated: {summary.reason}")


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(2)
