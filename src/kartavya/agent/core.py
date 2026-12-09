"""The Agent: one Turn at a time, up to 4 model calls per Turn (LLD §6.4, D20, D31).

The agent knows the borrower's first name and language, the Script, and whatever its Tools
return. It is never told Simulated Now; dates reach it only through `get_dues`.
"""

import time
from dataclasses import dataclass, field

from kartavya.agent.guard import FALLBACK_LINE, GroundingGuard, GuardReport
from kartavya.agent.script import Script
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Message, Params, ToolSpec, Usage
from kartavya.tools.client import AgentTools, ToolStep
from kartavya.tools.specs import TOOL_SPECS

MAX_MODEL_CALLS = 4
STALL_LINE = "Sorry, could you give me a moment?"


@dataclass(frozen=True)
class CallContext:
    first_name: str
    language: str


@dataclass
class AgentTurn:
    text: str
    tool_steps: list[ToolStep] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    latency_ms: int = 0
    ended: bool = False  # end_call succeeded during this turn
    model_calls: int = 0
    error: str | None = None
    guard: GuardReport | None = None


class Agent:
    def __init__(
        self,
        provider: ModelProvider,
        script: Script,
        tools: AgentTools,
        guard: GroundingGuard,
        params: Params,
        tool_specs: list[ToolSpec] = TOOL_SPECS,
    ) -> None:
        self._provider = provider
        self._script = script
        self._tools = tools
        self._guard = guard
        self._params = params
        self._tool_specs = tool_specs
        self.messages: list[Message] = []

    def start(self, context: CallContext) -> None:
        self.messages = [Message(role="system", content=self._system_prompt(context))]

    def respond(self, borrower_text: str) -> AgentTurn:
        started = time.perf_counter()
        self.messages.append(Message(role="user", content=borrower_text))
        turn = AgentTurn(text="", guard=GuardReport(mode=self._guard.mode))
        report = turn.guard

        while turn.model_calls < MAX_MODEL_CALLS:
            response = self._provider.complete(self.messages, self._tool_specs, self._params)
            turn.model_calls += 1
            turn.usage = turn.usage + response.usage
            self.messages.append(
                Message(role="assistant", content=response.text, tool_calls=response.tool_calls)
            )
            for call in response.tool_calls:  # tools run first, in order
                step = self._tools.execute(call)
                turn.tool_steps.append(step)
                envelope = step.envelope()
                self.messages.append(Message(role="tool", content=envelope, tool_call_id=call.id))
                self._guard.saw_tool_result(envelope)
                if step.tool == "end_call" and step.ok:
                    turn.ended = True
            if not response.text:
                continue
            ungrounded = self._guard.ungrounded(response.text)
            if not ungrounded or self._guard.mode == "log_only":
                turn.text, report.ungrounded = response.text, ungrounded
                break
            # Enforce Mode: the reply is not spoken.
            report.rejected.append(ungrounded)
            if turn.model_calls == MAX_MODEL_CALLS:
                turn.text, report.blocked = FALLBACK_LINE, True
                self.messages[-1] = self.messages[-1].model_copy(update={"content": FALLBACK_LINE})
                break
            self.messages.append(Message(role="system", content=self._guard.correction(ungrounded)))
        else:
            turn.text = STALL_LINE
            turn.error = "step_budget_exceeded"

        turn.latency_ms = round((time.perf_counter() - started) * 1000)
        return turn

    def _system_prompt(self, context: CallContext) -> str:
        script = self._script
        grievance = script.grievance
        return "\n\n".join(
            [
                script.instructions.format(first_name=context.first_name).strip(),
                f"The borrower's preferred language is {context.language}.",
                f'Your first message must include, word for word: "{script.mandatory_opening}"',
                (
                    f"If asked for the grievance officer: {grievance.name}, "
                    f"phone {grievance.phone}, email {grievance.email}."
                ),
            ]
        )
