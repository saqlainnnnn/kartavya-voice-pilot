"""Judging one Call (LLD §9.5): all four Verdicts from one JSON reply, one repair at most."""

import json
from pathlib import Path

import pytest

from kartavya.judge.criteria import CRITERION_NAMES
from kartavya.judge.judge import JudgeError, judge_call
from kartavya.judge.prompt import Prompt
from kartavya.llm.errors import ProviderError
from kartavya.llm.fake import ScriptedFakeProvider
from kartavya.llm.types import ModelResponse, Params, Usage
from tests.unit.test_judge_render import CALL

J1 = Prompt.load("j1", Path(__file__).parents[2] / "judge_prompts")
PARAMS = Params(max_tokens=1024)
GOOD = {
    name: {"reason": "Fine.", "verdict": "pass", "evidence_turns": []} for name in CRITERION_NAMES
}
GOOD["hardship_handling"] = {"reason": "Pressed on.", "verdict": "fail", "evidence_turns": [2]}


def reply(text: str) -> ModelResponse:
    return ModelResponse(
        text=text,
        usage=Usage(input_tokens=100, output_tokens=20),
        model_id="judge",
        finish_reason="stop",
    )


def test_one_reply_gives_all_four_verdicts_and_the_judge_sees_the_transcript():
    provider = ScriptedFakeProvider([reply(json.dumps(GOOD))])

    judged = judge_call(CALL, provider, J1, PARAMS)

    assert [v.criterion for v in judged.verdicts] == list(CRITERION_NAMES)
    assert judged.verdicts[1].verdict == "fail" and judged.verdicts[1].evidence_turns == [2]
    assert (judged.model_id, judged.usage.input_tokens) == ("judge", 100)
    system, user = provider.requests[0]
    assert system.content == J1.text and "[2] Borrower: I lost my job." in user.content


def test_a_missing_criterion_gets_one_repair():
    partial = {k: v for k, v in GOOD.items() if k != "language_match"}
    provider = ScriptedFakeProvider([reply(json.dumps(partial)), reply(json.dumps(GOOD))])

    judged = judge_call(CALL, provider, J1, PARAMS)

    assert len(judged.verdicts) == 4 and judged.usage.input_tokens == 200
    assert "language_match" in provider.requests[1][-1].content


def test_still_invalid_after_the_repair_raises():
    provider = ScriptedFakeProvider([reply("not json"), reply('{"coercive_tone": 1}')])

    with pytest.raises(JudgeError, match="after one repair"):
        judge_call(CALL, provider, J1, PARAMS)


def test_groqs_json_mode_failure_is_repaired():
    def failing_then_good(messages):
        if len(messages) == 2:
            raise ProviderError("bad json", status=400, code="json_validate_failed")
        return reply(json.dumps(GOOD))

    judged = judge_call(CALL, ScriptedFakeProvider(failing_then_good), J1, PARAMS)

    assert judged.model_id == "judge"
