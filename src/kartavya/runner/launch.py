"""Starting or resuming a Run from the command line (LLD §8.5, §8.6).

A new Run records its Manifest; a resumed Run takes its seeds, Arms and grounding mode from
the Manifest and refuses if any Script changed since (D28).
"""

import random
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from kartavya.agent.guard import GroundingMode
from kartavya.agent.script import Script
from kartavya.evaldb.repo import EvalRepo, RunRef
from kartavya.llm.cache import CachedProvider, CacheStore
from kartavya.llm.config import ModelsConfig, RoleConfig, build_provider
from kartavya.llm.pinned import PinnedProvider
from kartavya.llm.provider import ModelProvider
from kartavya.runner.backoff import BackoffProvider
from kartavya.runner.manifest import build_manifest
from kartavya.runner.run import BorrowerFactory
from kartavya.seeds.select import select_seeds
from kartavya.sim.simulated import SimulatedBorrower
from kartavya_common.clock import ist_date


class LaunchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Launch:
    run: RunRef
    seed_ids: list[str]
    arms: list[Script]
    grounding_mode: GroundingMode


def new_run(
    repo: EvalRepo,
    *,
    name: str,
    kind: str,
    seeds: str,
    arms: list[str],
    grounding_mode: GroundingMode,
    models: ModelsConfig,
    scripts_dir: Path,
    root: Path,
) -> Launch:
    if repo.run_name_taken(name):
        raise LaunchError(f"A run named {name!r} exists: resume it with --resume <run id>.")
    seed_ids = select_seeds(repo, seeds)
    scripts = [_script(scripts_dir, version) for version in arms]
    manifest = build_manifest(
        name=name,
        kind=kind,
        scripts=scripts,
        models=models,
        grounding_mode=grounding_mode,
        seed_ids=seed_ids,
        root=root,
    )
    run = repo.create_run(name=name, kind=kind, manifest=manifest)
    return Launch(run, seed_ids, scripts, grounding_mode)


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
    return Launch(run, manifest["seeds"], scripts, manifest["grounding_mode"])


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
