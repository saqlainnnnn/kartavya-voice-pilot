"""Starting and resuming Runs (LLD §8.5, §8.6)."""

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from kartavya.frozen import Frozen
from kartavya.llm.config import ModelsConfig
from kartavya.runner.launch import LaunchError, new_run, resume_run
from kartavya.seeds.generate import generate_set
from kartavya.seeds.store import store_set
from kartavya_demo.cli import app

REPO = Path(__file__).parents[2]
MODELS = ModelsConfig.load(REPO / "config" / "models.yaml")


@pytest.fixture
def scripts_dir(tmp_path) -> Path:
    shutil.copy(REPO / "agent_scripts" / "v1.yaml", tmp_path / "v1.yaml")
    return tmp_path


@pytest.fixture
def launch(loan, repo, scripts_dir):
    frozen = Frozen.load(REPO / "config" / "frozen.yaml").seeds
    store_set(generate_set("pilot", 6, 1, frozen), loan, repo)
    return lambda name="pilot-dev", kind="dev": new_run(
        repo,
        name=name,
        kind=kind,
        seeds="pilot:5",
        arms=["v1"],
        grounding_mode="log_only",
        models=MODELS,
        scripts_dir=scripts_dir,
        root=REPO,
    )


def test_a_new_run_records_its_manifest(launch, repo):
    started = launch()

    _, manifest, status = repo.load_run(started.run.id)
    assert status == "running" and started.seed_ids == manifest["seeds"]
    assert manifest["seeds"] == [f"pilot-00{i}" for i in range(1, 6)]
    assert manifest["scripts"] == {"v1": started.arms[0].content_hash}


def test_a_labelling_run_is_its_own_kind(launch, repo):
    started = launch("labelling", kind="labelling")

    assert repo.load_run(started.run.id)[0].kind == "labelling"


def test_a_name_can_be_used_once(launch):
    launch()
    with pytest.raises(LaunchError, match="resume it"):
        launch()


def test_a_resume_takes_everything_from_the_manifest(launch, repo, scripts_dir):
    started = launch()

    resumed = resume_run(repo, started.run.id, scripts_dir)

    assert (resumed.seed_ids, resumed.grounding_mode) == (started.seed_ids, "log_only")
    assert resumed.arms[0].content_hash == started.arms[0].content_hash


def test_a_resume_refuses_a_changed_script_or_a_finished_run(launch, repo, scripts_dir):
    started = launch()
    with (scripts_dir / "v1.yaml").open("a") as script:
        script.write("# edited\n")

    with pytest.raises(LaunchError, match="changed"):
        resume_run(repo, started.run.id, scripts_dir)

    repo.set_run_status(started.run.id, "completed")
    with pytest.raises(LaunchError, match="completed"):
        resume_run(repo, started.run.id, scripts_dir)


def test_the_command_refuses_an_incomplete_new_run():
    result = CliRunner().invoke(app, ["run", "--name", "x"])

    assert result.exit_code == 2 and "--seeds" in result.output
