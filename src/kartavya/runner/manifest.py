"""The Run Manifest (LLD §8.6, D40, D47): everything needed to say what a Run was.

Counted runs refuse a dirty working tree, so the git SHA names exactly the code that ran.
"""

import hashlib
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kartavya.agent.script import Script
from kartavya.graders.registry import GRADERS
from kartavya.llm.config import ModelsConfig


class DirtyWorkingTree(RuntimeError):
    pass


def git_state(root: Path) -> tuple[str, bool]:
    """(HEAD's SHA, whether anything tracked or untracked-but-not-ignored differs from it)."""
    sha = _git(root, "rev-parse", "HEAD")
    dirty = bool(_git(root, "status", "--porcelain"))
    return sha, dirty


def build_manifest(
    *,
    name: str,
    kind: str,
    scripts: list[Script],
    models: ModelsConfig,
    grounding_mode: str,
    pairs: list[tuple[str, str]],
    root: Path,
) -> dict[str, Any]:
    sha, dirty = git_state(root)
    if dirty and kind == "counted":
        raise DirtyWorkingTree("A counted run needs a clean working tree: commit or stash first.")
    return {
        "name": name,
        "kind": kind,
        "created_at": datetime.now(UTC).isoformat(),
        "git_sha": sha,
        "dirty": dirty,
        "uv_lock_sha256": _sha256(root / "uv.lock"),
        "frozen_sha256": _sha256(root / "config" / "frozen.yaml"),
        "scripts": {s.version: s.content_hash for s in scripts},
        "models": models.model_dump(mode="json"),
        "grounding_mode": grounding_mode,
        "seeds": list(dict.fromkeys(seed_id for seed_id, _ in pairs)),
        "pairs": [list(pair) for pair in pairs],
        "graders": {g.name: g.version for g in GRADERS},
        "python": platform.python_version(),
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def tag_state(root: Path, tag: str, sha: str) -> tuple[str | None, bool]:
    """(the tag's commit, whether it is an ancestor of `sha`), or (None, False) if no tag."""
    try:
        tagged = _git(root, "rev-parse", f"{tag}^{{commit}}")
    except subprocess.CalledProcessError:
        return None, False
    before = (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", tagged, sha],
            cwd=root,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )
    return tagged, before
