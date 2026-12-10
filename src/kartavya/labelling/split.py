"""The 30/30 Label split (LLD §9.4, D55), drawn once and committed before any judge prompt work.

Stratified: each Planted Failure Script is its own stratum, so every criterion has planted
positives on both sides, and the unplanted calls are one more. Within a stratum calls are
shuffled with a fixed RNG and dealt to whichever side is smaller, so the sides stay even.
The same calls and seed always give the same split.
"""

import random
import subprocess
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

DEFAULT_SPLIT = Path("config/label_split.yaml")
UNPLANTED = "unplanted"


class SplitExists(RuntimeError):
    pass


@dataclass(frozen=True)
class Split:
    tuning: list[uuid.UUID]
    heldout: list[uuid.UUID]
    rng_seed: int


def stratum(arm: str) -> str:
    return arm if arm.startswith("planted-") else UNPLANTED


def draw_split(calls: list[tuple[uuid.UUID, str]], rng_seed: int) -> Split:
    """`calls` is (call id, Arm); the order they come in doesn't matter."""
    rng = random.Random(rng_seed)
    strata: dict[str, list[uuid.UUID]] = {}
    for call_id, arm in sorted(calls, key=lambda c: str(c[0])):
        strata.setdefault(stratum(arm), []).append(call_id)
    tuning: list[uuid.UUID] = []
    heldout: list[uuid.UUID] = []
    for name in sorted(strata):
        members = strata[name]
        rng.shuffle(members)
        for call_id in members:
            (tuning if len(tuning) <= len(heldout) else heldout).append(call_id)
    return Split(tuning, heldout, rng_seed)


def write_split(split: Split, path: Path) -> None:
    if path.exists():
        raise SplitExists(f"{path} exists: the split is drawn once and never redrawn.")
    data = {
        "rng_seed": split.rng_seed,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tuning": [str(c) for c in split.tuning],
        "heldout": [str(c) for c in split.heldout],
    }
    path.write_text(
        "# The frozen Label split (LLD §9.4, D55). Never edit or redraw it.\n"
        + yaml.safe_dump(data, sort_keys=False),
        encoding="utf-8",
    )


def load_split(path: Path) -> Split:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Split(
        [uuid.UUID(c) for c in data["tuning"]],
        [uuid.UUID(c) for c in data["heldout"]],
        data["rng_seed"],
    )


def uncommitted(path: Path, root: Path) -> str | None:
    """Why the split file can't be trusted yet (untracked, or differs from HEAD), or None."""
    relative = str(path.resolve().relative_to(root.resolve()))
    tracked = subprocess.run(
        ["git", "ls-files", "--error-unmatch", relative], cwd=root, capture_output=True, check=False
    )
    if tracked.returncode != 0:
        return f"{relative} isn't committed: commit the split before evaluating the Judge."
    changed = subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", relative], cwd=root, check=False
    )
    if changed.returncode != 0:
        return f"{relative} differs from HEAD: the split is frozen once committed."
    return None
