"""Starting or resuming a Run from the command line (LLD §8.5, §8.6).

A new Run records its Manifest; a resumed Run takes its pairs, Arms and grounding mode from
the Manifest and refuses if any Script changed since (D28). A Run is either `--seeds` crossed
with `--arms`, or an explicit list of (seed, arm) pairs from a file (LLD §9.3).
"""

import random
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import yaml

from kartavya.agent.guard import GroundingMode
from kartavya.agent.script import Script
from kartavya.analysis.plan import Plan
from kartavya.evaldb.repo import EvalRepo, RunRef
from kartavya.llm.cache import CachedProvider, CacheStore
from kartavya.llm.config import ModelsConfig, RoleConfig, build_provider
from kartavya.llm.pinned import PinnedProvider
from kartavya.llm.provider import ModelProvider
from kartavya.runner.backoff import BackoffProvider
from kartavya.runner.manifest import PlanNotFrozen, build_manifest, check_frozen_plan
from kartavya.runner.run import BorrowerFactory, Pair, cross
from kartavya.seeds.select import select_seeds
from kartavya.sim.simulated import SimulatedBorrower
from kartavya_common.clock import ist_date


class LaunchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Launch:
    run: RunRef
    pairs: list[Pair]
    arms: list[Script]
    grounding_mode: GroundingMode

    @property
    def seed_ids(self) -> list[str]:
        return list(dict.fromkeys(seed_id for seed_id, _ in self.pairs))


def load_pairs(path: Path) -> list[Pair]:
    """A pairs file: a YAML list of `{seed: <id>, arm: <Script version>}`."""
    entries = yaml.safe_load(path.read_text()) or []
    try:
        pairs = [(str(entry["seed"]), str(entry["arm"])) for entry in entries]
    except (TypeError, KeyError) as exc:
        raise LaunchError(f"{path}: every entry needs a seed and an arm.") from exc
    if not pairs:
        raise LaunchError(f"{path} lists no pairs.")
    if len(set(pairs)) != len(pairs):
        raise LaunchError(f"{path} lists a pair twice.")
    return pairs


def new_run(
    repo: EvalRepo,
    *,
    name: str,
    kind: str,
    seeds: str | None = None,
    arms: list[str] | None = None,
    pairs: list[Pair] | None = None,
    plan: tuple[Path, str] | None = None,
    grounding_mode: GroundingMode,
    models: ModelsConfig,
    scripts_dir: Path,
    root: Path,
) -> Launch:
    if repo.run_name_taken(name):
        raise LaunchError(f"A run named {name!r} exists: resume it with --resume <run id>.")
    if pairs is None:
        if seeds is None or not arms:
            raise LaunchError("A new run needs --seeds and --arms, or --pairs.")
        pairs = cross(select_seeds(repo, seeds), arms)
    else:
        missing = sorted({s for s, _ in pairs if repo.find_seed(s) is None})
        if missing:
            raise LaunchError(f"No such seeds: {', '.join(missing)}.")
    scripts = [_script(scripts_dir, version) for version in dict.fromkeys(a for _, a in pairs)]
    frozen = _frozen_plan(plan, pairs, root) if plan is not None else None
    manifest = build_manifest(
        name=name,
        kind=kind,
        scripts=scripts,
        models=models,
        grounding_mode=grounding_mode,
        pairs=pairs,
        root=root,
        plan=frozen,
    )
    run = repo.create_run(name=name, kind=kind, manifest=manifest)
    return Launch(run, pairs, scripts, grounding_mode)


def _frozen_plan(plan: tuple[Path, str], pairs: list[Pair], root: Path) -> dict[str, str]:
    """Refuse unless the plan is frozen under its tag and this run is the run it plans."""
    path, tag = plan
    try:
        loaded = Plan.load(path)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise LaunchError(f"Can't use plan {path}: {exc}") from exc
    try:
        tag_sha = check_frozen_plan(root, path, loaded.content_hash, tag)
    except PlanNotFrozen as exc:
        raise LaunchError(str(exc)) from exc
    arms = tuple(dict.fromkeys(arm for _, arm in pairs))
    sets = {seed_id.split("-")[0] for seed_id, _ in pairs}
    if arms != loaded.arms or sets != {loaded.seed_set}:
        raise LaunchError(
            f"The plan runs set {loaded.seed_set} with Arms {', '.join(loaded.arms)}; "
            f"this run has set {', '.join(sorted(sets))} with Arms {', '.join(arms)}."
        )
    return {"path": str(path), "hash": loaded.content_hash, "tag": tag, "tag_sha": tag_sha}


def resume_run(repo: EvalRepo, run_id: uuid.UUID, scripts_dir: Path) -> Launch:
    run, manifest, status = repo.load_run(run_id)
    if status in ("completed", "invalidated"):
        raise LaunchError(f"Run {run.name} is {status}; it can't be resumed.")
    scripts = []
    for version, content_hash in manifest["scripts"].items():
        script = _script(scripts_dir, version)
        if script.content_hash != content_hash:
            raise LaunchError(f"Script {version} changed since run {run.name} started.")
        scripts.append(script)
    pairs = [(seed_id, arm) for seed_id, arm in manifest.get("pairs") or []] or cross(
        manifest["seeds"], list(manifest["scripts"])
    )  # manifests from before pairs were recorded hold the cross product
    return Launch(run, pairs, scripts, manifest["grounding_mode"])


def role_provider(
    config: RoleConfig, keys: dict[str, str | None], store: CacheStore
) -> ModelProvider:
    """A role's provider for a Run: pinned to its model id, then the cache, then back-off, so
    cache hits never wait and every answer, cached or not, is checked against the pin."""
    raw = build_provider(config, **keys)
    retrying = BackoffProvider(raw, sleep=time.sleep, rng=random.Random())
    return PinnedProvider(CachedProvider(retrying, store), config.model_id)


def simulated_borrowers(
    config: RoleConfig, keys: dict[str, str | None], store: CacheStore
) -> BorrowerFactory:
    provider = role_provider(config, keys, store)
    params = config.params()
    return lambda seed, profile: SimulatedBorrower(
        provider, profile, ist_date(seed.simulated_now), params
    )


def _script(scripts_dir: Path, version: str) -> Script:
    path = scripts_dir / f"{version}.yaml"
    if not path.exists():
        raise LaunchError(f"No Script {version}: expected {path}.")
    return Script.load(path)
