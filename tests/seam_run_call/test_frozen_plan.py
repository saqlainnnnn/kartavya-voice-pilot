"""The freeze-ab guard (LLD §9.8, D60): a planned run needs its plan frozen under a tag."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from kartavya.frozen import Frozen
from kartavya.llm.config import ModelsConfig
from kartavya.runner.launch import LaunchError, new_run
from kartavya.seeds.generate import generate_set
from kartavya.seeds.store import store_set

REPO = Path(__file__).parents[2]
MODELS = ModelsConfig.load(REPO / "config" / "models.yaml")


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def root(tmp_path, loan, repo) -> Path:
    """A checkout with Scripts v1 and v2 and a plan for pilot seeds, committed (not tagged)."""
    store_set(
        generate_set("pilot", 6, 1, Frozen.load(REPO / "config" / "frozen.yaml").seeds), loan, repo
    )
    (tmp_path / "config").mkdir()
    (tmp_path / "agent_scripts").mkdir()
    for name in ("uv.lock", "config/frozen.yaml", "agent_scripts/v1.yaml", "agent_scripts/v2.yaml"):
        shutil.copy(REPO / name, tmp_path / name)
    plan = yaml.safe_load((REPO / "config" / "ab_plan.yaml").read_text())
    (tmp_path / "config" / "ab_plan.yaml").write_text(yaml.safe_dump({**plan, "seed_set": "pilot"}))
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "plan")
    return tmp_path


def start(repo, root, arms=("v1", "v2"), name="ab"):
    return new_run(
        repo,
        name=name,
        kind="dev",
        seeds="pilot:6",
        arms=list(arms),
        plan=(root / "config" / "ab_plan.yaml", "freeze-ab"),
        grounding_mode="log_only",
        models=MODELS,
        scripts_dir=root / "agent_scripts",
        root=root,
    )


def test_a_run_under_a_frozen_plan_records_the_plan_and_tag(repo, root):
    git(root, "tag", "freeze-ab")

    started = start(repo, root)

    plan = repo.load_run(started.run.id)[1]["plan"]
    assert plan["tag"] == "freeze-ab" and len(plan["tag_sha"]) == 40 and len(plan["hash"]) == 64


def test_a_missing_tag_is_refused(repo, root):
    with pytest.raises(LaunchError, match="No tag freeze-ab"):
        start(repo, root)


def test_a_tag_that_isnt_an_ancestor_is_refused(repo, root):
    git(root, "switch", "-qc", "side")
    git(root, "commit", "-q", "--allow-empty", "-m", "side")
    git(root, "tag", "freeze-ab")
    git(root, "switch", "-q", "-")

    with pytest.raises(LaunchError, match="isn't an ancestor"):
        start(repo, root)


def test_a_plan_changed_since_the_tag_is_refused(repo, root):
    git(root, "tag", "freeze-ab")
    plan = root / "config" / "ab_plan.yaml"
    plan.write_text(plan.read_text().replace("n: 90", "n: 80"))
    git(root, "commit", "-qam", "edit the plan")

    with pytest.raises(LaunchError, match="differs from the one tagged"):
        start(repo, root)


def test_a_run_that_isnt_the_planned_one_is_refused(repo, root):
    git(root, "tag", "freeze-ab")

    with pytest.raises(LaunchError, match="Arms v1, v2"):
        start(repo, root, arms=("v2", "v1"))
