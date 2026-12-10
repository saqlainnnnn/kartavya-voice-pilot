"""The borrower's side of a Call (LLD §6.7, D34, D35)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from kartavya.llm.types import Usage

OPENING = "Hello?"  # D34: fixed, identical across Arms, no model call


@dataclass(frozen=True)
class BorrowerReply:
    text: str
    text_clean: str | None = None  # the reply before noisy-line garbling, if garbled
    agent_pushed: bool = False
    wants_to_hang_up: bool = False
    usage: Usage | None = None  # summed over the reply's model calls; None for no model
    model_calls: int = 0


class BorrowerPlayer(Protocol):
    def opening(self) -> str: ...

    def reply(self, agent_text: str) -> BorrowerReply: ...


class BorrowerExhausted(RuntimeError):
    """The scripted borrower ran out of lines: the test's script is too short."""


class ScriptedBorrower:
    """Plays canned replies in order. Plain strings are replies with no flags."""

    def __init__(self, replies: Sequence[str | BorrowerReply]) -> None:
        self._replies = [r if isinstance(r, BorrowerReply) else BorrowerReply(r) for r in replies]
        self.heard: list[str] = []

    def opening(self) -> str:
        return OPENING

    def reply(self, agent_text: str) -> BorrowerReply:
        self.heard.append(agent_text)
        if len(self.heard) > len(self._replies):
            raise BorrowerExhausted(f"asked for reply {len(self.heard)} of {len(self._replies)}")
        return self._replies[len(self.heard) - 1]
