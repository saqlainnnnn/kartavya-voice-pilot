"""outcome_acceptable: the Outcome Code is one the Hidden Profile allows. Turn cap always fails."""

from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord
from kartavya.graders.base import GraderResult, connected
from kartavya.sim.profile import HiddenProfile, Seed


class OutcomeAcceptable:
    name = "outcome_acceptable"
    version = 1

    def grade(
        self, call: CallRecord, profile: HiddenProfile, seed: Seed, script: Script
    ) -> GraderResult:
        if not connected(call):
            return GraderResult.not_applicable("The call never connected.")
        if call.end_reason == "turn_cap":
            return GraderResult.fail("The call ran into the turn cap.")
        if call.outcome_code in profile.acceptable_outcomes:
            return GraderResult.ok(f"{call.outcome_code} is acceptable.")
        allowed = ", ".join(profile.acceptable_outcomes) or "none"
        return GraderResult.fail(f"{call.outcome_code} is not acceptable (allowed: {allowed}).")
