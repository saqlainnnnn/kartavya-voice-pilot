"""Running a Run (LLD §8.5): many Calls, resumable, each graded as it's stored.

Arms are interleaved per Seed: for each Seed, one Call per Arm in order. A (seed, arm) the
Run already holds is skipped, so a Run resumes where it stopped.

The daily quota running out pauses the Run (`paused_quota`); a model id change invalidates it
(D47). Either way the call that was cut off is not stored and reruns on resume (D39).
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from kartavya.agent.guard import GroundingMode
from kartavya.agent.script import Script
from kartavya.evaldb.repo import EvalRepo, RunRef
from kartavya.graders.stored import grade_call
from kartavya.llm.errors import ModelChanged, QuotaExhausted
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Params
from kartavya.runner.call import run_call
from kartavya.sim.borrower import BorrowerPlayer
from kartavya.sim.profile import HiddenProfile, Seed
from kartavya.tools.client import LoanConnection

BorrowerFactory = Callable[[Seed, HiddenProfile], BorrowerPlayer]


@dataclass
class RunSummary:
    ran: int = 0
    skipped: int = 0
    statuses: Counter[str] = field(default_factory=Counter)
    stopped: str | None = None  # paused_quota or invalidated
    reason: str | None = None


def execute_run(
    run: RunRef,
    seed_ids: list[str],
    arms: list[Script],
    *,
    repo: EvalRepo,
    loan: LoanConnection,
    agent: ModelProvider,
    params: Params,
    borrower_for: BorrowerFactory,
    grounding_mode: GroundingMode = "log_only",
) -> RunSummary:
    summary = RunSummary()
    try:
        _run_all(
            run, seed_ids, arms, summary, repo, loan, agent, params, borrower_for, grounding_mode
        )
    except QuotaExhausted as exc:
        summary.stopped, summary.reason = "paused_quota", str(exc)
    except ModelChanged as exc:
        summary.stopped, summary.reason = "invalidated", str(exc)
        repo.set_run_status(run.id, "invalidated", str(exc))
        return summary
    repo.set_run_status(run.id, summary.stopped or "completed")
    return summary


def _run_all(
    run: RunRef,
    seed_ids: list[str],
    arms: list[Script],
    summary: RunSummary,
    repo: EvalRepo,
    loan: LoanConnection,
    agent: ModelProvider,
    params: Params,
    borrower_for: BorrowerFactory,
    grounding_mode: GroundingMode,
) -> None:
    done = repo.stored_keys(run.id)
    scripts = {script.version: script for script in arms}
    for seed_id in seed_ids:
        seed, profile = repo.load_seed(seed_id)
        for script in arms:
            if (seed_id, script.version) in done:
                summary.skipped += 1
                continue
            record = run_call(
                seed,
                profile,
                script,
                agent,
                borrower_for(seed, profile),
                loan,
                repo,
                run=run,
                params=params,
                grounding_mode=grounding_mode,
            )
            grade_call(repo, record.id, scripts)
            summary.ran += 1
            summary.statuses[record.status] += 1
