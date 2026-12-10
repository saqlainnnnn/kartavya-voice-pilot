"""The operator's command line (LLD §6.10, §8.5, §9.5): migrate, grade, show, run, judge
and label.

`seed` and `call` need the Loan System in process, so `kartavya_demo.cli` adds them.
"""

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from sqlalchemy import create_engine
from sqlalchemy.exc import NoResultFound

from kartavya.analysis.plan import Plan
from kartavya.evaldb.migrate import upgrade
from kartavya.evaldb.repo import CallRecord, EvalRepo, StoredGraderResult, VerdictKey
from kartavya.frozen import Frozen
from kartavya.graders.stored import grade_stored
from kartavya.judge.batch import judge_run
from kartavya.judge.prompt import DEFAULT_PROMPTS_DIR, Prompt, PromptChanged
from kartavya.judge.validate import NotReady, as_record, format_evals, validate
from kartavya.labelling.persona import PERSONA_FIDELITY, persona_sample, persona_view
from kartavya.labelling.session import (
    SessionSummary,
    label_calls,
    labelling_order,
    relabel_sample,
    round_two_refusal,
)
from kartavya.labelling.split import (
    DEFAULT_SPLIT,
    SplitExists,
    draw_split,
    load_split,
    uncommitted,
    write_split,
)
from kartavya.llm.config import MissingApiKey, ModelsConfig
from kartavya.reports.ab import render_ab
from kartavya.reports.ab_inputs import ab_inputs
from kartavya.reports.capacity import Limits
from kartavya.reports.judge import render_judge
from kartavya.reports.pilot import PilotInputs, render_pilot
from kartavya.reports.scope import NotAMetricRun, check_metric_run
from kartavya.reports.sim import SimInputs, render_sim
from kartavya.runner.launch import (
    LaunchError,
    load_pairs,
    new_run,
    resume_run,
    role_provider,
    simulated_borrowers,
)
from kartavya.runner.manifest import DirtyWorkingTree, tag_state
from kartavya.runner.run import execute_run
from kartavya.seeds.select import SeedSelectionError
from kartavya.served import LoanSystemUnavailable, served_loan_connection
from kartavya.settings import VendorSettings
from kartavya.simcheck.persona_check import PROMPT_HASH as PERSONA_PROMPT_HASH
from kartavya.simcheck.persona_check import check_run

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
    pairs: Annotated[
        Path | None, typer.Option(help="A YAML list of {seed, arm} to run instead of --seeds.")
    ] = None,
    kind: Annotated[str, typer.Option(help="counted (clean tree only), dev or labelling.")] = "dev",
    plan: Annotated[
        Path | None, typer.Option(help="A frozen analysis plan, e.g. config/ab_plan.yaml.")
    ] = None,
    plan_tag: Annotated[
        str | None, typer.Option(help="The tag freezing the plan, e.g. freeze-ab.")
    ] = None,
    resume: Annotated[uuid.UUID | None, typer.Option(help="Resume this run.")] = None,
    enforce: Annotated[bool, typer.Option("--enforce", help="Grounding in Enforce Mode.")] = False,
    scripts_dir: Annotated[
        Path, typer.Option(help="Where the Scripts live.")
    ] = DEFAULT_SCRIPTS_DIR,
) -> None:
    """Run Calls with the real agent and Simulated Borrower against the served Loan System."""
    if resume is None and (
        name is None
        or (seeds is None) == (pairs is None)
        or kind not in ("counted", "dev", "labelling")
    ):
        _fail(
            "A new run needs --name, one of --seeds or --pairs, and --kind counted|dev|labelling"
            " (or --resume <run id>)."
        )
    if (plan is None) != (plan_tag is None):
        _fail("--plan and --plan-tag go together.")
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
                    seeds=seeds,
                    arms=arms.split(","),
                    pairs=load_pairs(pairs) if pairs is not None else None,
                    plan=(plan, plan_tag) if plan is not None and plan_tag else None,
                    grounding_mode="enforce" if enforce else "log_only",
                    models=models,
                    scripts_dir=scripts_dir,
                    root=Path.cwd(),
                )
            summary = execute_run(
                launch.run,
                launch.pairs,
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


@app.command()
def judge(
    run: Annotated[uuid.UUID, typer.Option(help="The run whose Calls to judge.")],
    prompt: Annotated[str, typer.Option(help="Judge prompt version, e.g. j1.")],
    prompts_dir: Annotated[
        Path, typer.Option(help="Where the judge prompts live.")
    ] = DEFAULT_PROMPTS_DIR,
) -> None:
    """Give every Call in a run its four Verdicts; resumes where the last pass stopped."""
    repo = _repo()
    try:
        repo.load_run(run)
    except NoResultFound:
        _fail(f"No run {run}.")
    try:
        loaded = Prompt.load(prompt, prompts_dir)
        models = ModelsConfig.load()
        provider = role_provider(models.judge, VendorSettings().provider_keys(), repo.model_cache())
        summary = judge_run(
            run,
            repo=repo,
            provider=provider,
            prompt=loaded,
            model_id=models.judge.model_id,
            params=models.judge.params(),
        )
    except FileNotFoundError:
        _fail(f"No judge prompt {prompt} in {prompts_dir}.")
    except (PromptChanged, MissingApiKey) as exc:
        _fail(str(exc))
    typer.echo(
        f"Judged {summary.judged} calls with {prompt}; {summary.skipped} skipped "
        f"(already judged or no turns), {len(summary.failed)} failed."
    )
    for call_id, error in summary.failed:
        typer.echo(f"  {call_id}: {error}", err=True)
    if summary.stopped == "quota":
        typer.echo("Stopped: the daily quota is used up. Run the same command again to resume.")
    elif summary.stopped == "model_changed":
        _fail(f"Stopped: {summary.reason}")


@app.command("persona-check")
def persona_check(
    run: Annotated[uuid.UUID, typer.Option(help="The run whose Borrowers to check.")],
) -> None:
    """Check every Call's Borrower against its Persona card; resumes where the last pass stopped."""
    repo = _repo()
    try:
        repo.load_run(run)
    except NoResultFound:
        _fail(f"No run {run}.")
    models = ModelsConfig.load()
    try:
        provider = role_provider(
            models.persona_check, VendorSettings().provider_keys(), repo.model_cache()
        )
    except MissingApiKey as exc:
        _fail(str(exc))
    summary = check_run(
        run,
        repo=repo,
        provider=provider,
        model_id=models.persona_check.model_id,
        params=models.persona_check.params(),
    )
    typer.echo(
        f"Checked {summary.checked} calls; {summary.skipped} skipped "
        f"(already checked or no turns), {len(summary.failed)} failed."
    )
    for call_id, error in summary.failed:
        typer.echo(f"  {call_id}: {error}", err=True)
    if summary.stopped == "quota":
        typer.echo("Stopped: the daily quota is used up. Run the same command again to resume.")
    elif summary.stopped == "model_changed":
        _fail(f"Stopped: {summary.reason}")


@app.command("judge-eval")
def judge_eval(
    split: Annotated[str, typer.Option(help="tuning or heldout.")],
    prompt: Annotated[str, typer.Option(help="Judge prompt version, e.g. j1.")],
    split_file: Annotated[Path, typer.Option(help="The frozen Label split.")] = DEFAULT_SPLIT,
    prompts_dir: Annotated[
        Path, typer.Option(help="Where the judge prompts live.")
    ] = DEFAULT_PROMPTS_DIR,
) -> None:
    """Score the Judge against round 1 Labels; every held-out look is logged."""
    if split not in ("tuning", "heldout"):
        _fail("--split is tuning or heldout.")
    if not split_file.exists():
        _fail(f"No {split_file}: draw it with `kartavya label-split` first.")
    refusal = uncommitted(split_file, Path.cwd())
    if refusal:
        _fail(refusal)
    frozen = load_split(split_file)
    repo, model_id = _repo(), ModelsConfig.load().judge.model_id
    try:
        loaded = Prompt.load(prompt, prompts_dir)
        loaded.check_against(repo.verdict_prompt_hashes(prompt))
        evals = validate(getattr(frozen, split), repo, prompt, model_id)
    except FileNotFoundError:
        _fail(f"No judge prompt {prompt} in {prompts_dir}.")
    except (PromptChanged, NotReady) as exc:
        _fail(str(exc))
    typer.echo(f"Judge {prompt} ({model_id}) on the {split} split\n")
    typer.echo(format_evals(evals))
    if split == "heldout":
        repo.log_heldout_eval(VerdictKey(prompt, loaded.content_hash, model_id), as_record(evals))
        typer.echo(f"\nLogged: held-out evaluation {len(repo.heldout_evals())} so far.")


@app.command("label-split")
def label_split(
    run: Annotated[list[uuid.UUID], typer.Option(help="A run whose calls to split; repeat it.")],
    rng_seed: Annotated[int, typer.Option(help="Seed for the shuffle.")] = 1,
    out: Annotated[Path, typer.Option(help="Where the split goes.")] = DEFAULT_SPLIT,
) -> None:
    """Draw the frozen 30/30 Label split of the given runs' calls (never redrawn)."""
    repo = _repo()
    calls = []
    for run_id in run:
        try:
            repo.load_run(run_id)
        except NoResultFound:
            _fail(f"No run {run_id}.")
        for call_id in repo.calls_for_run(run_id):
            call = repo.load_call(call_id)
            if call.turns:  # gate-refused calls have nothing to label
                calls.append((call_id, call.arm))
    split = draw_split(calls, rng_seed)
    try:
        write_split(split, out)
    except SplitExists as exc:
        _fail(str(exc))
    typer.echo(
        f"Wrote {out}: {len(split.tuning)} tuning, {len(split.heldout)} held-out calls. "
        "Commit it before any judge prompt work."
    )


@app.command()
def label(
    round_: Annotated[
        int, typer.Option("--round", help="1: first pass; 2: blind relabel of 15, a week on.")
    ] = 1,
    split: Annotated[Path, typer.Option(help="The frozen Label split.")] = DEFAULT_SPLIT,
    persona: Annotated[
        bool, typer.Option("--persona", help="Spot-check the simulator on a pilot run instead.")
    ] = False,
    run: Annotated[uuid.UUID | None, typer.Option(help="The pilot run, with --persona.")] = None,
) -> None:
    """Label calls blind, p / f / n per criterion; q stops, running again resumes."""
    repo = _repo()
    if persona:
        if run is None:
            _fail("--persona needs --run <pilot run id>.")
        _label_personas(repo, run)
        return
    if round_ not in (1, 2):
        _fail("--round is 1 or 2.")
    if not split.exists():
        _fail(f"No {split}: draw it with `kartavya label-split` first.")
    frozen = load_split(split)
    calls = frozen.tuning + frozen.heldout
    if round_ == 1:
        order = labelling_order(calls)
    else:
        refusal = round_two_refusal(calls, repo, datetime.now(UTC))
        if refusal:
            _fail(refusal)
        order = relabel_sample(calls)
    _report_session(label_calls(order, round_, repo=repo, read=input, show=typer.echo), order)


def _label_personas(repo: EvalRepo, run: uuid.UUID) -> None:
    personas: dict[uuid.UUID, str] = {}
    for call_id in repo.calls_for_run(run):
        call = repo.load_call(call_id)
        if call.turns:
            personas[call_id] = repo.load_seed(call.seed_id)[0].persona
    order = persona_sample(list(personas.items()))
    summary = label_calls(
        order,
        1,
        repo=repo,
        read=input,
        show=typer.echo,
        criteria=(PERSONA_FIDELITY,),
        view=lambda call: persona_view(call, personas[call.id]),
    )
    _report_session(summary, order)


def _report_session(summary: SessionSummary, order: list[uuid.UUID]) -> None:
    if summary.quit:
        typer.echo(f"Stopped with {summary.calls_left} calls left; run again to resume.")
    else:
        typer.echo(f"Done: all {len(order)} calls labelled.")


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(2)


report_app = typer.Typer(help="Reports over stored Runs.")
app.add_typer(report_app, name="report")


@report_app.command("pilot")
def report_pilot(
    run: Annotated[uuid.UUID, typer.Option(help="The pilot run.")],
    limits: Annotated[
        Path, typer.Option(help="Free-tier limits (see config/limits.example.yaml).")
    ],
    days: Annotated[float, typer.Option(help="Days you'll spend on phase 2 runs.")] = 14,
    out_dir: Annotated[Path, typer.Option(help="Reports go in <out-dir>/<run id>/.")] = Path(
        "runs"
    ),
) -> None:
    """Write the pilot report: cost per call, the phase 2 budget, grader rates, outcomes."""
    repo = _repo()
    try:
        run_ref, manifest, status = repo.load_run(run)
        check_metric_run(run_ref.name, run_ref.kind)
    except NoResultFound:
        _fail(f"No run {run}.")
    except NotAMetricRun as exc:
        _fail(str(exc))
    calls = []
    for call_id in repo.calls_for_run(run):
        call = repo.load_call(call_id)
        _, profile = repo.load_seed(call.seed_id)
        calls.append((call, profile, repo.grader_results(call_id)))
    freeze = tag_state(Path.cwd(), "freeze-pilot", manifest.get("git_sha", "HEAD"))
    text = render_pilot(
        PilotInputs(
            run_ref.name, str(run), status, manifest, freeze, calls, Limits.load(limits), days
        )
    )
    path = out_dir / str(run) / "pilot.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    typer.echo(f"Wrote {path}")


@report_app.command("judge")
def report_judge() -> None:
    """Print the latest held-out Judge results, the held-out look count and self-agreement."""
    repo = _repo()
    typer.echo(render_judge(repo.heldout_evals(), repo.labels(1), repo.labels(2)), nl=False)


@report_app.command("sim")
def report_sim(
    run: Annotated[list[uuid.UUID], typer.Option(help="A pilot or A/B run; repeat it.")],
) -> None:
    """Print Persona fidelity, the Pushover Rate and Patience adherence, and the spot-check."""
    repo, models = _repo(), ModelsConfig.load()
    calls = []
    for run_id in run:
        try:
            ref, _, _ = repo.load_run(run_id)
            check_metric_run(ref.name, ref.kind)
        except NoResultFound:
            _fail(f"No run {run_id}.")
        except NotAMetricRun as exc:
            _fail(str(exc))
        for call_id in repo.calls_for_run(run_id):
            call = repo.load_call(call_id)
            seed, profile = repo.load_seed(call.seed_id)
            calls.append((call, profile, seed.persona))
    ids = {call.id for call, _, _ in calls}
    checks = repo.persona_checks(models.persona_check.model_id, PERSONA_PROMPT_HASH)
    spot = {
        call_id: value
        for (call_id, criterion), value in repo.labels(1).items()
        if criterion == "persona_fidelity" and call_id in ids
    }
    typer.echo(render_sim(SimInputs(calls, checks, spot)), nl=False)


@report_app.command("ab")
def report_ab(
    run: Annotated[uuid.UUID, typer.Option(help="The A/B run.")],
    scripts_dir: Annotated[
        Path, typer.Option(help="Where the Scripts live.")
    ] = DEFAULT_SCRIPTS_DIR,
    out_dir: Annotated[Path, typer.Option(help="Reports go in <out-dir>/<run id>/.")] = Path(
        "runs"
    ),
) -> None:
    """Write the A/B report: per-Arm and paired metrics, the winner, the Script diff."""
    repo = _repo()
    try:
        ref, manifest, _ = repo.load_run(run)
        check_metric_run(ref.name, ref.kind)
    except NoResultFound:
        _fail(f"No run {run}.")
    except NotAMetricRun as exc:
        _fail(str(exc))
    if not manifest.get("plan"):
        _fail(f"Run {ref.name} wasn't started under a frozen plan (--plan, --plan-tag).")
    plan = Plan.load(Path(manifest["plan"]["path"]))
    if plan.content_hash != manifest["plan"]["hash"]:
        _fail(f"{manifest['plan']['path']} changed since run {ref.name} started.")
    text = render_ab(
        ab_inputs(
            repo,
            ref,
            plan,
            ModelsConfig.load().judge.model_id,
            Frozen.load().promise_kept,
            scripts_dir,
        )
    )
    path = out_dir / str(run) / "ab.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    typer.echo(f"Wrote {path}")
