"""Judging one Call (LLD §9.5): one model call in JSON mode returns all four Verdicts.

The reply is `{criterion: {reason, verdict, evidence_turns}}` for every criterion. Invalid
JSON or a missing criterion gets one repair request; if that's still invalid, `JudgeError`
and nothing is stored, so the next pass retries.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model

from kartavya.evaldb.repo import CallRecord, StoredVerdict
from kartavya.judge.criteria import CRITERION_NAMES
from kartavya.judge.prompt import Prompt
from kartavya.judge.render import render_transcript
from kartavya.llm.errors import ProviderError
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Message, Params, Usage

REPAIR = (
    "Reply again as valid JSON only: one object with a key for every criterion ("
    + ", ".join(CRITERION_NAMES)
    + '), each {"reason": ..., "verdict": "pass" | "fail" | "unknown", "evidence_turns": [...]}.'
)


class JudgeError(RuntimeError):
    """The Judge model gave no valid reply, even after a repair request."""


class _Verdict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reason: str = Field(min_length=1)
    verdict: Literal["pass", "fail", "unknown"]
    evidence_turns: list[int] = []


_Reply = create_model(
    "_Reply",
    __config__=ConfigDict(extra="ignore"),
    **{name: (_Verdict, ...) for name in CRITERION_NAMES},
)


@dataclass(frozen=True)
class Judged:
    verdicts: list[StoredVerdict]
    usage: Usage
    model_id: str


def judge_call(call: CallRecord, provider: ModelProvider, prompt: Prompt, params: Params) -> Judged:
    params = params.model_copy(update={"json_mode": True})
    messages = [
        Message(role="system", content=prompt.text),
        Message(role="user", content="The call:\n\n" + render_transcript(call)),
    ]
    usage = Usage()
    raw, parsed, model_id, usage = _ask(provider, messages, params, usage)
    if parsed is None:
        repair = [
            *messages,
            Message(role="assistant", content=raw),
            Message(role="user", content=REPAIR),
        ]
        raw, parsed, model_id, usage = _ask(provider, repair, params, usage)
        if parsed is None:
            raise JudgeError(f"invalid Judge reply after one repair: {raw[:200]!r}")
    verdicts = [
        StoredVerdict(name, v.verdict, v.reason.strip(), v.evidence_turns)
        for name in CRITERION_NAMES
        for v in [getattr(parsed, name)]
    ]
    return Judged(verdicts, usage, model_id)


def _ask(
    provider: ModelProvider, messages: list[Message], params: Params, usage: Usage
) -> tuple[str, BaseModel | None, str, Usage]:
    try:
        response = provider.complete(messages, None, params)
    except ProviderError as exc:
        if exc.code == "json_validate_failed":  # Groq's JSON mode check failed
            return str(exc), None, "", usage
        raise
    raw = response.text or ""
    usage = usage + response.usage
    try:
        return raw, _Reply.model_validate_json(raw), response.model_id, usage
    except ValidationError:
        return raw, None, response.model_id, usage
