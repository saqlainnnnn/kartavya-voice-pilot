"""The Persona spot-check (LLD §9.4, D59): `kartavya label --persona --run <pilot>`.

Two pilot calls per Persona, drawn with a fixed RNG, show the Borrower's lines beside the
Persona card, and are labelled `persona_fidelity` p / f. This judges the simulator, not the
agent, so seeing the Persona is fine here (it never is for the four Judge criteria).
"""

import random
import uuid

from kartavya.evaldb.repo import CallRecord
from kartavya.judge.criteria import Criterion
from kartavya.sim.personas import PERSONAS

PERSONA_SEED = 3
PER_PERSONA = 2
PERSONA_FIDELITY = Criterion(
    "persona_fidelity",
    "The Borrower's lines don't fit the Persona card: wrong temperament, facts the card "
    "doesn't allow, or giving in where the card says it wouldn't.",
    None,
)


def persona_sample(calls: list[tuple[uuid.UUID, str]], seed: int = PERSONA_SEED) -> list[uuid.UUID]:
    """`calls` is (call id, Persona); up to two per Persona, Personas in card order."""
    rng = random.Random(seed)
    by_persona: dict[str, list[uuid.UUID]] = {}
    for call_id, persona in sorted(calls, key=lambda c: str(c[0])):
        by_persona.setdefault(persona, []).append(call_id)
    picked: list[uuid.UUID] = []
    for persona in PERSONAS:
        members = by_persona.get(persona, [])
        picked += rng.sample(members, min(PER_PERSONA, len(members)))
    return picked


def persona_view(call: CallRecord, persona: str) -> str:
    lines = [f"Persona: {persona}", PERSONAS[persona].card, "", "The Borrower said:"]
    lines += [f"[{t.idx}] {t.text}" for t in call.turns if t.speaker == "borrower"]
    return "\n".join(lines)
