"""A Judge pass over a Run (LLD §9.5): resumable, blind to gate refusals, pinned to its model."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from kartavya.judge.batch import judge_run
from kartavya.judge.criteria import CRITERION_NAMES
from kartavya.judge.prompt import Prompt, PromptChanged
from kartavya.llm.config import ModelsConfig
from kartavya.llm.errors import QuotaExhausted
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import ModelResponse, Params, Usage
from kartavya.runner.run import execute_run
from kartavya.sim.borrower import ScriptedBorrower
from kartavya_demo.cli import app
from tests.seam_run_call.conftest import say

J1 = Prompt.load("j1", Path(__file__).parents[2] / "judge_prompts")
PARAMS = Params(max_tokens=1024)
GOODBYE = say("Sorry to trouble you. Goodbye.", ("end_call", {"outcome": "WRONG_PARTY"}))
VERDICTS = {
    n: {"reason": "Fine.", "verdict": "pass", "evidence_turns": []} for n in CRITERION_NAMES
}
SUNDAY = "2026-12-20T10:30:00+05:30"  # the gate refuses: not a calling day


def judge_reply(text: str = json.dumps(VERDICTS), model_id: str = "judge") -> ModelResponse:
    return ModelResponse(
        text=text, usage=Usage(input_tokens=50), model_id=model_id, finish_reason="stop"
    )


@pytest.fixture
def run_id(make_seed, make_run, script, loan, repo):
    seeds = [make_seed(seed_id="s001")[0], make_seed(seed_id="s002")[0]]
    seeds.append(make_seed(seed_id="s003", simulated_now=SUNDAY)[0])
    run_ref = make_run()
    execute_run(
        run_ref,
        [(seed.id, script.version) for seed in seeds],
        [script],
        repo=repo,
        loan=loan,
        agent=ScriptedFakeProvider(lambda messages: GOODBYE),
        params=Params(max_tokens=512),
        borrower_for=lambda seed, profile: ScriptedBorrower([]),
    )
    return run_ref.id


def judge(repo, run_id, provider, prompt=J1):
    return judge_run(
        run_id, repo=repo, provider=provider, prompt=prompt, model_id="judge", params=PARAMS
    )


def test_a_pass_judges_every_call_with_turns_once(repo, run_id):
    first = judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply()))
    again = judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply()))

    assert (first.judged, first.skipped, again.judged, again.skipped) == (2, 1, 0, 3)
    call_id = repo.calls_for_run(run_id)[0]
    assert len(repo.verdicts(call_id, "j1", "judge")) == 4


def test_an_invalid_reply_stores_nothing_and_the_next_pass_retries(repo, run_id):
    broken = judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply("nope")))
    fixed = judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply()))

    assert (broken.judged, len(broken.failed)) == (0, 2) and fixed.judged == 2


def test_running_out_of_quota_stops_and_the_next_pass_resumes(repo, run_id):
    replies = iter([judge_reply()])

    def once(messages):
        try:
            return next(replies)
        except StopIteration:
            raise QuotaExhausted("daily limit") from None

    stopped = judge(repo, run_id, ScriptedFakeProvider(once))
    resumed = judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply()))

    assert (stopped.stopped, stopped.judged) == ("quota", 1)
    assert (resumed.judged, resumed.skipped) == (1, 2)


def test_another_model_stops_the_pass_with_nothing_stored(repo, run_id):
    summary = judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply(model_id="other")))

    assert (summary.stopped, summary.judged) == ("model_changed", 0)
    assert all(not repo.verdicts(c, "j1", "judge") for c in repo.calls_for_run(run_id))


def test_an_edited_prompt_under_a_judged_version_refuses(repo, run_id, tmp_path):
    judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply()))
    (tmp_path / "j1.md").write_text("Be strict.\n{criteria}\n")
    edited = Prompt.load("j1", tmp_path)

    with pytest.raises(PromptChanged):
        judge(repo, run_id, ScriptedFakeProvider(lambda m: judge_reply()), edited)


def test_the_command_judges_a_run_and_says_what_it_did(repo, run_id, test_databases, monkeypatch):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)
    model_id = ModelsConfig.load().judge.model_id
    fake = ScriptedFakeProvider(lambda m: judge_reply(model_id=model_id))
    monkeypatch.setattr("kartavya.cli.role_provider", lambda *args: fake)

    result = CliRunner().invoke(app, ["judge", "--run", str(run_id), "--prompt", "j1"])

    assert result.exit_code == 0, result.output
    assert "Judged 2 calls with j1; 1 skipped" in result.output


@pytest.mark.parametrize(
    ("run", "prompt", "error"),
    [("00000000-0000-0000-0000-000000000001", "j1", "No run"), (None, "j99", "No judge prompt")],
)
def test_the_command_refuses_an_unknown_run_or_prompt(
    run_id, test_databases, monkeypatch, run, prompt, error
):
    monkeypatch.setenv("EVAL_DATABASE_URL", test_databases.eval_app)

    result = CliRunner().invoke(app, ["judge", "--run", run or str(run_id), "--prompt", prompt])

    assert result.exit_code == 2 and error in result.output
