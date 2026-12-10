"""A hand-run Call (LLD §8.7): you play the Borrower against the real agent.

Stored in its own `manual` Run, so it's never counted in any metric, then graded.
"""

import uuid
from pathlib import Path

from kartavya.agent.guard import GroundingMode
from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord, EvalRepo
from kartavya.graders.stored import grade_stored
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Params
from kartavya.runner.call import run_call
from kartavya.sim.borrower import BorrowerPlayer
from kartavya.tools.client import LoanConnection


def play_manual(
    seed_id: str,
    script_path: Path,
    mode: GroundingMode,
    *,
    loan: LoanConnection,
    repo: EvalRepo,
    agent: ModelProvider,
    params: Params,
    borrower: BorrowerPlayer,
) -> CallRecord:
    script = Script.load(script_path)
    seed, profile = repo.load_seed(seed_id)
    run = repo.create_run(
        name=f"manual-{uuid.uuid4().hex[:8]}",
        kind="manual",
        manifest={
            "script_version": script.version,
            "script_hash": script.content_hash,
            "agent_model": agent.model_id,
            "grounding_mode": mode,
            "seeds": [seed.id],
        },
    )
    record = run_call(
        seed,
        profile,
        script,
        agent,
        borrower,
        loan,
        repo,
        run=run,
        params=params,
        grounding_mode=mode,
    )
    grade_stored(repo, script_path.parent, run_id=run.id)
    return record
