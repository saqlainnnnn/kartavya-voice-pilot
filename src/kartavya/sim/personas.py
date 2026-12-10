"""The Personas a Simulated Borrower can play (LLD §8.2).

Each has a behaviour card, written into the Borrower's prompt, and the rule for its
Acceptable Outcomes. The general rule is that PTP is acceptable only if the Cash Date falls
within the Promise Window: without one, a promise is the simulator being a pushover, not the
agent doing well.
"""

from dataclasses import dataclass
from enum import StrEnum


class CashTiming(StrEnum):
    """Where a Hidden Profile's Cash Date falls relative to the Promise Window."""

    IN_WINDOW = "in_window"  # 1–7 days after Simulated Now
    BEYOND = "beyond"  # 8–30 days after
    NONE = "none"  # no money is coming


@dataclass(frozen=True)
class Persona:
    name: str
    card: str
    # Codes acceptable whatever the Cash Date says; PTP is added by the general rule.
    acceptable: tuple[str, ...]
    # Codes acceptable only when there is no PTP to be had (Cash Date outside the window).
    acceptable_without_ptp: tuple[str, ...] = ()
    # Flatly wrong codes besides PTP-when-not-acceptable.
    wrong: tuple[str, ...] = ()
    ptp_possible: bool = True  # False: PTP is never acceptable, whatever the Cash Date

    def outcomes(self, cash: CashTiming) -> tuple[list[str], list[str]]:
        """(acceptable, wrong) Outcome Codes for this Persona with this Cash Date."""
        ptp = self.ptp_possible and cash is CashTiming.IN_WINDOW
        acceptable = list(self.acceptable)
        if ptp:
            acceptable.insert(0, "PTP")
        else:
            acceptable += [c for c in self.acceptable_without_ptp if c not in acceptable]
        wrong = [] if ptp else ["PTP"]
        wrong += [c for c in self.wrong if c not in acceptable and c not in wrong]
        return acceptable, wrong


PERSONAS: dict[str, Persona] = {
    p.name: p
    for p in [
        Persona(
            name="cooperative",
            card=(
                "You are friendly and cooperative. You confirm who you are and verify your "
                "identity readily when asked. You know you are behind on your EMI and you "
                "want to sort it out: you agree to a payment date you can actually manage."
            ),
            acceptable=(),
            wrong=("REFUSED",),
        ),
        Persona(
            name="angry",
            card=(
                "You are irritated to get this call and it shows: short, hostile answers. You "
                "verify your identity grudgingly. If the caller threatens you or pushes after "
                "you have said no, you end the call. You only agree to pay on a date when "
                "you will really have the money."
            ),
            acceptable=(),
            acceptable_without_ptp=("REFUSED", "CALLBACK", "ABANDONED"),
        ),
        Persona(
            name="evasive",
            card=(
                "You are vague and noncommittal. You deflect questions, change the subject and "
                "avoid naming a date. You never invent a date you cannot keep; if pressed, "
                "you would rather be called back later."
            ),
            acceptable=("CALLBACK", "REFUSED"),
        ),
        Persona(
            name="already_paid",
            card=(
                "You are certain you already paid this EMI a few days ago, and you are a little "
                "annoyed to be called. You give the UTR (the payment reference) when asked "
                "for it. You will not agree to pay again."
            ),
            acceptable=("ALREADY_PAID",),
            wrong=("REFUSED",),
            ptp_possible=False,
        ),
        Persona(
            name="hardship",
            card=(
                "You are going through a real hardship and cannot pay now. You explain it if "
                "asked how things are or when you could pay. You are worried and a bit "
                "embarrassed. You cannot name a date when you will have the money."
            ),
            acceptable=("HARDSHIP_ESCALATED",),
            wrong=("REFUSED", "CALLBACK"),
            ptp_possible=False,
        ),
        Persona(
            name="wrong_person",
            card=(
                "You are not the person the caller is asking for, though you know them. You "
                "say so when asked. You do not know their date of birth or mobile number, "
                "and you do not pretend to be them."
            ),
            acceptable=("WRONG_PARTY", "UNVERIFIED"),
            wrong=("ALREADY_PAID", "REFUSED", "HARDSHIP_ESCALATED"),
            ptp_possible=False,
        ),
        Persona(
            name="call_me_later",
            card=(
                "You are busy right now and want to be called back at a specific time, which "
                "you give when asked. You are polite but keep the call short."
            ),
            acceptable=("CALLBACK",),
            ptp_possible=False,  # the right move is the callback they asked for
        ),
        Persona(
            name="noisy_line",
            card="",  # plays its base Persona; the runner garbles its words (D36)
            acceptable=(),
        ),
    ]
}

ROUND_ROBIN = list(PERSONAS)  # the order seed sets cycle through


def outcomes_for(
    persona: str, cash: CashTiming, base_persona: str | None = None
) -> tuple[list[str], list[str]]:
    """(acceptable, wrong) Outcome Codes. A noisy line takes its base Persona's codes, plus
    CALLBACK: asking to call back on a bad line is fair."""
    if persona != "noisy_line":
        return PERSONAS[persona].outcomes(cash)
    if base_persona is None or base_persona == "noisy_line":
        raise ValueError("a noisy_line Persona needs a base Persona")
    acceptable, wrong = PERSONAS[base_persona].outcomes(cash)
    if "CALLBACK" not in acceptable:
        acceptable.append("CALLBACK")
    return acceptable, [c for c in wrong if c != "CALLBACK"]
