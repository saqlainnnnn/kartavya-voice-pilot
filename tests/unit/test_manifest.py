"""The Run Manifest (LLD §8.6) against a throwaway git repository."""

import subprocess
from pathlib import Path

import pytest

from kartavya.agent.script import Script
from kartavya.llm.config import ModelsConfig
from kartavya.runner.manifest import DirtyWorkingTree, build_manifest

REPO = Path(__file__).parents[2]
V1 = Script.load(REPO / "agent_scripts" / "v1.yaml")
MODELS = ModelsConfig.load(REPO / "config" / "models.yaml")


@pytest.fixture
def root(tmp_path) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "frozen.yaml").write_text("x: 1\n")
    (tmp_path / "uv.lock").write_text("lock\n")
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    return tmp_path


def manifest(root: Path, kind: str = "counted") -> dict:
    return build_manifest(
        name="pilot",
        kind=kind,
        scripts=[V1],
        models=MODELS,
        grounding_mode="log_only",
        pairs=[("pilot-001", "v1")],
        root=root,
    )


def test_a_clean_tree_gives_a_complete_manifest(root):
    m = manifest(root)

    assert len(m["git_sha"]) == 40 and m["dirty"] is False
    assert m["scripts"] == {"v1": V1.content_hash}
    assert m["models"]["agent"]["model_id"] == MODELS.agent.model_id
    assert m["graders"]["grounding"] >= 1 and m["seeds"] == ["pilot-001"]
    assert m["pairs"] == [["pilot-001", "v1"]]
    assert len(m["frozen_sha256"]) == len(m["uv_lock_sha256"]) == 64


def test_a_counted_run_refuses_a_dirty_tree_but_a_dev_run_records_it(root):
    (root / "config" / "frozen.yaml").write_text("x: 2\n")

    with pytest.raises(DirtyWorkingTree):
        manifest(root)
    assert manifest(root, kind="dev")["dirty"] is True


def test_an_untracked_file_is_dirty(root):
    (root / "new.yaml").write_text("y\n")

    with pytest.raises(DirtyWorkingTree):
        manifest(root)
