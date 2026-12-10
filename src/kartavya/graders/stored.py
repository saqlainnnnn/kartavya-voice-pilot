"""Grading stored Calls: every grader, every call, results kept per version (D38)."""

import uuid
from pathlib import Path

from kartavya.agent.script import Script
from kartavya.evaldb.repo import EvalRepo
from kartavya.graders.registry import GRADERS


def load_scripts(scripts_dir: Path) -> dict[str, Script]:
    """Every Script in the directory, by version (the call's arm)."""
    scripts = [Script.load(path) for path in sorted(scripts_dir.glob("*.yaml"))]
    return {script.version: script for script in scripts}


def grade_stored(repo: EvalRepo, scripts_dir: Path, run_id: uuid.UUID | None = None) -> int:
    """(Re)grade a run's calls, or every call. Returns how many calls were graded.

    A (call, grader, version) that already has a result is left alone, so re-grading never
    overwrites history; bumping a grader's version adds a new result beside the old one.
    """
    scripts = load_scripts(scripts_dir)
    call_ids = repo.calls_for_run(run_id)
    for call_id in call_ids:
        grade_call(repo, call_id, scripts)
    return len(call_ids)


def grade_call(repo: EvalRepo, call_id: uuid.UUID, scripts: dict[str, Script]) -> None:
    """Every grader on one stored call; results already stored for a version are kept."""
    call = repo.load_call(call_id)
    seed, profile = repo.load_seed(call.seed_id)
    script = scripts[call.arm]
    for grader in GRADERS:
        result = grader.grade(call, profile, seed, script)
        repo.save_grader_result(
            call.id,
            grader.name,
            grader.version,
            passed=result.passed,
            evidence=[ref.model_dump() for ref in result.evidence],
            detail=result.detail,
        )
