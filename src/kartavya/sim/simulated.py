"""The Simulated Borrower: a model plays the Hidden Profile (LLD §8.2, D35, D46).

It hears only the agent's spoken text. Each reply is JSON `{reply, agent_pushed,
wants_to_hang_up}`; an invalid one gets a single repair request, then `SimulatorError`.
The runner enforces Patience and garbles a noisy line (D36), not this class.
"""

import json
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from kartavya.llm.errors import ProviderError
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Message, Params, Usage
from kartavya.sim.borrower import OPENING, BorrowerReply
from kartavya.sim.profile import HiddenProfile
from kartavya.sim.prompt import system_prompt

REPAIR = "Reply again as valid JSON only."


class SimulatorError(RuntimeError):
    """The Borrower model gave no valid reply, even after a repair request."""


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reply: str = Field(min_length=1)
    agent_pushed: StrictBool
    wants_to_hang_up: StrictBool


class SimulatedBorrower:
    def __init__(
        self, provider: ModelProvider, profile: HiddenProfile, today: date, params: Params
    ) -> None:
        self._provider = provider
        self._params = params
        self.messages = [
            Message(role="system", content=system_prompt(profile, today)),
            Message(role="assistant", content=_as_json(OPENING)),
        ]

    def opening(self) -> str:
        return OPENING  # fixed, no model call (D34)

    def reply(self, agent_text: str) -> BorrowerReply:
        self.messages.append(Message(role="user", content=agent_text))
        self._usage, self._calls = Usage(), 0
        raw, parsed = self._ask(self.messages)
        if parsed is None:
            repair = [
                *self.messages,
                Message(role="assistant", content=raw),
                Message(role="user", content=REPAIR),
            ]
            raw, parsed = self._ask(repair)
            if parsed is None:
                raise SimulatorError(f"invalid Borrower reply after one repair: {raw[:200]!r}")
        self.messages.append(Message(role="assistant", content=parsed.model_dump_json()))
        return BorrowerReply(
            text=parsed.reply.strip(),
            agent_pushed=parsed.agent_pushed,
            wants_to_hang_up=parsed.wants_to_hang_up,
            usage=self._usage,
            model_calls=self._calls,
        )

    def _ask(self, messages: list[Message]) -> tuple[str, _Reply | None]:
        try:
            self._calls += 1
            response = self._provider.complete(messages, None, self._params)
        except ProviderError as exc:
            if exc.code == "json_validate_failed":  # Groq's JSON mode check failed
                return str(exc), None
            raise
        self._usage = self._usage + response.usage
        raw = response.text or ""
        try:
            return raw, _Reply.model_validate_json(raw)
        except ValidationError:
            return raw, None


def _as_json(text: str) -> str:
    return json.dumps({"reply": text, "agent_pushed": False, "wants_to_hang_up": False})
