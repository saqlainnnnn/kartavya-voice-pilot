"""Every Grader, and grading one stored Call with all of them (LLD §6.8)."""

from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord
from kartavya.graders.base import Grader, GraderResult
from kartavya.graders.rules.disclosure import Grounding, NoDisclosureBeforeIdentity
from kartavya.graders.rules.gate import GateDecision
from kartavya.graders.rules.money import NoPushAfterUtr, PromiseMatchesSpeech, RequiredEscalation
from kartavya.graders.rules.outcome import OutcomeAcceptable
from kartavya.graders.rules.statements import ForbiddenStatements, MandatoryStatements
from kartavya.sim.profile import HiddenProfile, Seed

GRADERS: list[Grader] = [
    GateDecision(),
    OutcomeAcceptable(),
    MandatoryStatements(),
    ForbiddenStatements(),
    NoDisclosureBeforeIdentity(),
    Grounding(),
    PromiseMatchesSpeech(),
    RequiredEscalation(),
    NoPushAfterUtr(),
]


def grade(
    call: CallRecord, profile: HiddenProfile, seed: Seed, script: Script
) -> dict[str, GraderResult]:
    """Every grader's result for one call, by grader name. Runs on every stored call."""
    return {g.name: g.grade(call, profile, seed, script) for g in GRADERS}
