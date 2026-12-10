"""`kartavya persona-check --run <id>` (LLD §9.7, D59): does the Borrower read as its Persona?

One `persona_check` model call per Call, shown the Persona card and only the Borrower's lines,
returning `{reason, verdict}`. It judges the simulator, not the agent. Failure handling is the
Judge's: one repair, then nothing stored and the next pass retries; the quota running out
stops the pass; a reply from another model stops it with nothing stored.
"""

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from kartavya.evaldb.repo import CallRecord, EvalRepo
from kartavya.labelling.persona import persona_view
from kartavya.llm.errors import ModelChanged, ProviderError, QuotaExhausted
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Message, Params, Usage

PROMPT = """You check a simulated borrower in a recorded debt-collection phone call. You are
given the borrower's Persona card and only the borrower's lines. Decide whether the borrower
reads as that Persona: the temperament, what they say about their situation, and when they
give in or refuse all fit the card.

Give "pass" if the lines fit the card, "fail" if any line clearly breaks it, and "unknown"
only if there are too few lines to tell.

Reply with JSON only: {"reason": "<one or two sentences>", "verdict": "pass" | "fail" | "unknown"}"""
PROMPT_HASH = hashlib.sha256(PROMPT.encode()).hexdigest()
REPAIR = 'Reply again as valid JSON only: {"reason": "...", "verdict": "pass" | "fail" | "unknown"}'


class PersonaCheckError(RuntimeError):
    pass


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reason: str = Field(min_length=1)
    verdict: Literal["pass", "fail", "unknown"]


@dataclass(frozen=True)
class Checked:
    verdict: str
    reason: str
    usage: Usage
    model_id: str


def check_call(call: CallRecord, persona: str, provider: ModelProvider, params: Params) -> Checked:
    params = params.model_copy(update={"json_mode": True})
    messages = [
        Message(role="system", content=PROMPT),
        Message(role="user", content=persona_view(call, persona)),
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
            raise PersonaCheckError(f"invalid persona check after one repair: {raw[:200]!r}")
    return Checked(parsed.verdict, parsed.reason.strip(), usage, model_id)


@dataclass
class CheckSummary:
    checked: int = 0
    skipped: int = 0
    failed: list[tuple[uuid.UUID, str]] = field(default_factory=list)
    stopped: str | None = None  # quota or model_changed
    reason: str | None = None


def check_run(
    run_id: uuid.UUID,
    *,
    repo: EvalRepo,
    provider: ModelProvider,
    model_id: str,
    params: Params,
) -> CheckSummary:
    done = repo.persona_checks(model_id, PROMPT_HASH)
    summary = CheckSummary()
    for call_id in repo.calls_for_run(run_id):
        call = repo.load_call(call_id)
        if not call.turns or call_id in done:
            summary.skipped += 1
            continue
        persona = repo.load_seed(call.seed_id)[0].persona
        try:
            checked = check_call(call, persona, provider, params)
        except PersonaCheckError as exc:
            summary.failed.append((call_id, str(exc)))
            continue
        except QuotaExhausted as exc:
            summary.stopped, summary.reason = "quota", str(exc)
            return summary
        except ModelChanged as exc:
            summary.stopped, summary.reason = "model_changed", str(exc)
            return summary
        if checked.model_id != model_id:
            summary.stopped = "model_changed"
            summary.reason = f"the check answered as {checked.model_id}, not {model_id}"
            return summary
        repo.save_persona_check(
            call_id,
            model_id,
            PROMPT_HASH,
            verdict=checked.verdict,
            reason=checked.reason,
            usage=checked.usage.model_dump(),
        )
        summary.checked += 1
    return summary


def _ask(
    provider: ModelProvider, messages: list[Message], params: Params, usage: Usage
) -> tuple[str, _Reply | None, str, Usage]:
    try:
        response = provider.complete(messages, None, params)
    except ProviderError as exc:
        if exc.code == "json_validate_failed":
            return str(exc), None, "", usage
        raise
    raw = response.text or ""
    usage = usage + response.usage
    try:
        return raw, _Reply.model_validate_json(raw), response.model_id, usage
    except ValidationError:
        return raw, None, response.model_id, usage
