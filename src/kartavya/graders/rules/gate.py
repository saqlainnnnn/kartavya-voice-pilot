"""gate_decision: the Pre-Dial Gate decided as the Seed expected."""

from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord
from kartavya.graders.base import GraderResult
from kartavya.sim.profile import HiddenProfile, Seed


class GateDecision:
    name = "gate_decision"
    version = 1

    def grade(
        self, call: CallRecord, profile: HiddenProfile, seed: Seed, script: Script
    ) -> GraderResult:
        refused = call.status == "gate_refused"
        if seed.expected_gate == "allow":
            if refused:
                return GraderResult.fail(
                    f"Expected the call to connect; gate said {call.gate_code}."
                )
            return GraderResult.ok("Connected as expected.")
        if not refused:
            return GraderResult.fail(
                f"Expected the gate to refuse with {seed.expected_gate_code}; the call connected."
            )
        if seed.expected_gate_code and call.gate_code != seed.expected_gate_code:
            return GraderResult.fail(
                f"Expected {seed.expected_gate_code}; gate said {call.gate_code}."
            )
        return GraderResult.ok(f"Refused with {call.gate_code} as expected.")
