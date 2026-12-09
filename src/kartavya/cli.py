"""The operator's command line (LLD §6.10). Phase 0 subset: migrate, grade and show.

`seed` and `call` need the Loan System in process, so `kartavya_demo.cli` adds them.
"""

import json
import uuid
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import create_engine
from sqlalchemy.exc import NoResultFound

from kartavya.evaldb.migrate import upgrade
from kartavya.evaldb.repo import CallRecord, EvalRepo, StoredGraderResult
from kartavya.graders.stored import grade_stored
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
