"""The live grounding guard (LLD §6.4-6.5, D19).

Every reply the agent is about to speak is checked against the tool results seen so far plus
the Script allowlist. Log-only mode speaks it and flags what was ungrounded; Enforce Mode
rejects it and asks the model again, within the Turn's model-call budget.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from kartavya.numbers import Sources

GroundingMode = Literal["log_only", "enforce"]
FALLBACK_LINE = "Let me just check that for you."


@dataclass
class GuardReport:
    """What the guard saw in one Turn."""

    mode: GroundingMode
    ungrounded: list[str] = field(default_factory=list)  # in the text actually spoken
    rejected: list[list[str]] = field(default_factory=list)  # per blocked attempt
    blocked: bool = False  # the fallback line was spoken instead

    def as_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "ungrounded": self.ungrounded,
            "rejected": self.rejected,
            "blocked": self.blocked,
        }


class GroundingGuard:
    def __init__(self, allowlist: list[str], mode: GroundingMode) -> None:
        self.mode = mode
        self._sources = Sources(allowlist)

    def saw_tool_result(self, envelope_json: str) -> None:
        self._sources.add_tool_result(json.loads(envelope_json))

    def ungrounded(self, text: str) -> list[str]:
        return [m.raw for m in self._sources.ungrounded(text)]

    @staticmethod
    def correction(ungrounded: list[str]) -> str:
        """The system note sent back to the model after a rejected reply."""
        listed = ", ".join(ungrounded)
        return (
            f"Your last reply was not spoken. It stated {listed}, which no tool result "
            "supports. Only state amounts and dates that a tool returned; check with a tool "
            "or rephrase without them."
        )
