"""`kartavya report sim` (LLD §9.7): does the Simulated Borrower behave as designed?

Persona fidelity per Persona (the `persona_check` model's verdicts), the Pushover Rate and
Patience adherence per Arm, and the human `persona_fidelity` spot-check against the
model's verdicts as counts (the N is too small for κ).
"""

import uuid
from collections import Counter
from dataclasses import dataclass

from kartavya.evaldb.repo import CallRecord
from kartavya.reports.outcomes import summarise_outcomes
from kartavya.sim.personas import PERSONAS
from kartavya.sim.profile import HiddenProfile
from kartavya.simcheck.metrics import pushover_by_arm
from kartavya.stats.intervals import Proportion, wilson


@dataclass(frozen=True)
class SimInputs:
    calls: list[tuple[CallRecord, HiddenProfile, str]]  # (call, profile, Persona)
    checks: dict[uuid.UUID, str]  # call id -> persona_check verdict
    spot_labels: dict[uuid.UUID, str]  # call id -> persona_fidelity Label


def render_sim(inputs: SimInputs) -> str:
    talked = [c for c in inputs.calls if c[0].turns]
    lines = ["# Simulator report", "", "## Persona fidelity (persona_check)", ""]
    lines += ["| Persona | Fits the card | Unknown | Not checked |", "|---|---|---|---|"]
    for persona in PERSONAS:
        ids = [call.id for call, _, p in talked if p == persona]
        if not ids:
            continue
        verdicts = Counter(inputs.checks.get(i, "missing") for i in ids)
        checked = verdicts["pass"] + verdicts["fail"] + verdicts["unknown"]
        fits = _rate(wilson(verdicts["pass"], checked)) if checked else "n/a"
        lines.append(f"| {persona} | {fits} | {verdicts['unknown']} | {verdicts['missing']} |")
    arms = sorted({call.arm for call, _, _ in talked})
    pushover = pushover_by_arm((call, profile) for call, profile, _ in talked)
    lines += ["", "## Per Arm", "", "| Arm | Pushover Rate | Patience adherence |", "|---|---|---|"]
    for arm in arms:
        patience = summarise_outcomes(
            [(call, profile) for call, profile, _ in inputs.calls if call.arm == arm]
        ).patience_adherence
        lines.append(f"| {arm} | {_rate(pushover.get(arm))} | {_rate(patience)} |")
    lines += ["", "## Spot-check: your Label vs persona_check", ""]
    spot = Counter(
        (label, inputs.checks.get(call_id, "not checked"))
        for call_id, label in inputs.spot_labels.items()
    )
    if not spot:
        lines.append("No spot-check Labels yet: run `kartavya label --persona --run <pilot>`.")
    lines += [f"- Label {label}, check {check}: {n}" for (label, check), n in sorted(spot.items())]
    return "\n".join(lines) + "\n"


def _rate(p: Proportion | None) -> str:
    if p is None:
        return "n/a"
    return f"{p.k}/{p.n} = {p.point:.2f} [{p.low:.2f}, {p.high:.2f}]"
