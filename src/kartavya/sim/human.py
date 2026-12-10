"""You as the Borrower, typing at the terminal (LLD §8.7).

Each reply is one line. Two markers set the flags a Simulated Borrower would give:
`/push` marks the agent's last turn as a Push, and `/bye` hangs up. Both are stripped from the
spoken text; end of input also hangs up.
"""

from collections.abc import Callable

from kartavya.sim.borrower import OPENING, BorrowerReply

PUSH, BYE = "/push", "/bye"
PROMPT = "You: "


class HumanBorrower:
    def __init__(
        self,
        read: Callable[[str], str] = input,
        show: Callable[[str], None] = print,
    ) -> None:
        self._read = read
        self._show = show

    def opening(self) -> str:
        self._show(f"You: {OPENING}")
        return OPENING

    def reply(self, agent_text: str) -> BorrowerReply:
        self._show(f"Agent: {agent_text}")
        while True:
            try:
                line = self._read(PROMPT)
            except EOFError:
                return BorrowerReply("Goodbye.", wants_to_hang_up=True)
            words = line.split()
            text = " ".join(w for w in words if w not in (PUSH, BYE))
            if text or BYE in words:
                return BorrowerReply(
                    text or "Goodbye.",
                    agent_pushed=PUSH in words,
                    wants_to_hang_up=BYE in words,
                )
