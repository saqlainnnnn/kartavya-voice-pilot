"""Gathering an A/B run's stored calls into `AbInputs` (LLD §9.8)."""

import difflib
from pathlib import Path

from kartavya.analysis.ab import (
    SeedCall,
    call_metrics,
    compare,
    pair_calls,
    pick_winner,
    zero_violation_bounds,
)
from kartavya.analysis.plan import Plan
from kartavya.evaldb.repo import EvalRepo, RunRef, StoredGraderResult
from kartavya.frozen import PromiseKeptParams
from kartavya.reports.ab import AbInputs
from kartavya.reports.outcomes import summarise_outcomes
from kartavya.simcheck.metrics import pushover_by_arm

# Plan metric names whose paired rows have other names, and those reported per Arm only.
EXPANDS = {"tokens_per_call": ["agent_tokens", "borrower_tokens"]}
PER_ARM_ONLY = {"pushover", "patience_adherence"}


def ab_inputs(
    repo: EvalRepo,
    run: RunRef,
    plan: Plan,
    judge_model: str,
    params: PromiseKeptParams,
    scripts_dir: Path,
) -> AbInputs:
    seed_calls, with_profiles = [], []
    for call_id in repo.calls_for_run(run.id):
        call = repo.load_call(call_id)
        seed, profile = repo.load_seed(call.seed_id)
        with_profiles.append((call, profile))
        metrics = None
        if call.status == "finished":
            fails = sum(
                v.verdict == "fail" for v in repo.verdicts(call_id, plan.judge_prompt, judge_model)
            )
            metrics = call_metrics(
                call, profile, _latest(repo.grader_results(call_id)), fails, params
            )
        seed_calls.append(SeedCall(call, seed.persona, metrics))
    pairing = pair_calls(seed_calls, plan.arms)
    names = [plan.primary, plan.guardrail, *plan.secondary]
    metrics_to_compare = [
        m for name in names if name not in PER_ARM_ONLY for m in EXPANDS.get(name, [name])
    ]
    comparisons = [
        c
        for m in metrics_to_compare
        if (
            c := compare(
                pairing,
                m,
                n_boot=plan.bootstrap.size,
                rng_seed=plan.bootstrap.rng_seed,
                alpha=plan.alpha,
            )
        )
        is not None
    ]
    primary = next(c for c in comparisons if c.metric == plan.primary)
    guardrail = next(c for c in comparisons if c.metric == plan.guardrail)
    talked = [(c, p) for c, p in with_profiles if c.turns]
    return AbInputs(
        run_name=run.name,
        run_id=str(run.id),
        plan=plan,
        pairing=pairing,
        comparisons=comparisons,
        zero_bounds=zero_violation_bounds(pairing, plan.alpha),
        winner=pick_winner(plan.arms, primary, guardrail),
        pushover=pushover_by_arm(talked),
        patience={
            arm: summarise_outcomes([(c, p) for c, p in talked if c.arm == arm]).patience_adherence
            for arm in plan.arms
        },
        script_diff=_diff(scripts_dir, *plan.arms),
    )


def _latest(results: list[StoredGraderResult]) -> list[StoredGraderResult]:
    """The newest version of each Grader (results come sorted by grader, then version)."""
    return list({r.grader: r for r in results}.values())


def _diff(scripts_dir: Path, a: str, b: str) -> str:
    old = (scripts_dir / f"{a}.yaml").read_text().splitlines()
    new = (scripts_dir / f"{b}.yaml").read_text().splitlines()
    return "\n".join(difflib.unified_diff(old, new, f"{a}.yaml", f"{b}.yaml", lineterm=""))
