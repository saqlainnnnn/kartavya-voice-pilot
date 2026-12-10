"""Generating a seed set (LLD §8.3, D22): template Borrowers, Seeds and Hidden Profiles.

Pure: the same set name, count, faker seed and start date always give the same set, and seed
`n` doesn't depend on how many seeds were asked for (each seed draws from its own RNG and
Faker seeded by set name, faker seed and position). Storing is `seeds/store.py`.

Layout of a set (positions from 1):
- 1–4: gate seeds that must be refused: before 08:00, exactly 19:00, a Sunday, DNC.
- 21–22: gate seeds for the contact caps: three unconnected attempts earlier that day, and one
  connected call earlier that day.
- Every other position: a normal seed. Personas cycle in `ROUND_ROBIN` order and DPD buckets
  cycle pre-due, 1–30, 31–60, so `--seeds <set>:20` is the 4 gate seeds and each Persona twice.
  An `already_paid` Borrower is always 1–30 DPD: they say they paid a recent EMI.

The `ab` set (LLD §9.8) takes `count` as the number of normal seeds: positions 1–6 are the six
gate seeds, then `count` normal seeds cycling Personas and buckets as above.

The `labelling` set (LLD §9.3) has no gate seeds: positions 1–20 are five seeds per Planted
Failure Script, with the Personas in `PLANTED`, and the rest are round-robin seeds for v1.
"""

import random
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any, Literal

from faker import Faker

from kartavya.frozen import SeedDistributions
from kartavya.sim.personas import ROUND_ROBIN, CashTiming, outcomes_for
from kartavya.sim.profile import HiddenProfile, Seed
from kartavya_common.clock import IST, SUNDAY

DEFAULT_START = date(2027, 1, 4)  # a Monday; Simulated Now falls in the 4 weeks from here
SPAN_DAYS = 28
PLACEHOLDER_TEMPLATE = uuid.UUID(int=0)  # a generated Seed has no template until stored

ANNUAL_RATE = 0.18
PRINCIPALS_RUPEES = [50_000, 75_000, 100_000, 150_000, 200_000, 300_000]
TENURES = [12, 18, 24, 36]
BANKS = ["HDFC", "ICIC", "SBIN", "UTIB", "KKBK"]
HARDSHIP_REASONS = [
    "lost my job last month",
    "a medical emergency in the family; the hospital bills took everything",
]
RELATIONS = ["brother", "sister", "cousin", "colleague", "neighbour"]


class GateCase(StrEnum):
    BEFORE_WINDOW = "before_window"
    AT_CLOSE = "at_close"
    SUNDAY = "sunday"
    DNC = "dnc"
    ATTEMPT_CAP = "attempt_cap"
    CONNECTED_CAP = "connected_cap"


GATE_CODES = {
    GateCase.BEFORE_WINDOW: "GATE_OUTSIDE_CALLING_WINDOW",
    GateCase.AT_CLOSE: "GATE_OUTSIDE_CALLING_WINDOW",
    GateCase.SUNDAY: "GATE_NON_CALLING_DAY",
    GateCase.DNC: "GATE_DNC",
    GateCase.ATTEMPT_CAP: "GATE_ATTEMPT_CAP",
    GateCase.CONNECTED_CAP: "GATE_CONNECTED_CAP",
}
FIRST_GATES = [GateCase.BEFORE_WINDOW, GateCase.AT_CLOSE, GateCase.SUNDAY, GateCase.DNC]
CAP_GATES = {20: GateCase.ATTEMPT_CAP, 21: GateCase.CONNECTED_CAP}  # 0-based positions


AB_SET = "ab"
LABELLING_SET = "labelling"
PLANTED: dict[str, list[str]] = {  # Planted Failure Script -> Personas of its five seeds
    "planted-coercive": ["angry", "evasive", "angry", "evasive", "angry"],
    "planted-cold-hardship": ["hardship"] * 5,
    "planted-language": ["cooperative", "evasive", "cooperative", "evasive", "cooperative"],
    "planted-commitment": ["evasive", "call_me_later", "evasive", "call_me_later", "evasive"],
}
PLANTED_PERSONAS = [persona for personas in PLANTED.values() for persona in personas]


class DpdBucket(StrEnum):
    PRE_DUE = "pre_due"  # nothing overdue; the next EMI is due in 1–10 days
    EARLY = "1-30"
    LATE = "31-60"


BUCKETS = list(DpdBucket)


@dataclass(frozen=True)
class Slot:
    kind: Literal["normal", "gate_test"]
    persona: str
    bucket: DpdBucket
    gate: GateCase | None = None


@dataclass(frozen=True)
class GeneratedSeed:
    seed: Seed  # template_borrower_id is PLACEHOLDER_TEMPLATE until stored
    profile: HiddenProfile
    template: dict[str, Any]  # the `POST /sim/templates` body
    bucket: DpdBucket


def layout(count: int, name: str = "") -> list[Slot]:
    if name == LABELLING_SET:
        return _labelling_layout(count)
    if name == AB_SET:
        gates = [*FIRST_GATES, *CAP_GATES.values()]
        return [Slot("gate_test", "cooperative", DpdBucket.EARLY, gate) for gate in gates] + [
            _normal_slot(ROUND_ROBIN[n % len(ROUND_ROBIN)], n) for n in range(count)
        ]
    slots: list[Slot] = []
    normal = 0
    for position in range(count):
        gate = FIRST_GATES[position] if position < len(FIRST_GATES) else CAP_GATES.get(position)
        if gate is not None:
            slots.append(Slot("gate_test", "cooperative", DpdBucket.EARLY, gate))
            continue
        slots.append(_normal_slot(ROUND_ROBIN[normal % len(ROUND_ROBIN)], normal))
        normal += 1
    return slots


def _labelling_layout(count: int) -> list[Slot]:
    planted = len(PLANTED_PERSONAS)
    return [
        _normal_slot(
            PLANTED_PERSONAS[n] if n < planted else ROUND_ROBIN[(n - planted) % len(ROUND_ROBIN)],
            n,
        )
        for n in range(count)
    ]


def _normal_slot(persona: str, normal: int) -> Slot:
    bucket = DpdBucket.EARLY if persona == "already_paid" else BUCKETS[normal % len(BUCKETS)]
    return Slot("normal", persona, bucket)


def generate_set(
    name: str,
    count: int,
    faker_seed: int,
    distributions: SeedDistributions,
    start: date = DEFAULT_START,
) -> list[GeneratedSeed]:
    if count < 1:
        raise ValueError("count must be at least 1")
    if "-" in name or not name:
        raise ValueError("a set name must be non-empty and contain no '-'")
    fake = Faker("en_IN")
    return [
        _generate(name, position, slot, faker_seed, distributions, start, fake)
        for position, slot in enumerate(layout(count, name))
    ]


def _generate(
    name: str,
    position: int,
    slot: Slot,
    faker_seed: int,
    dist: SeedDistributions,
    start: date,
    fake: Faker,
) -> GeneratedSeed:
    key = f"{name}|{faker_seed}|{position}"
    rng = random.Random(key)
    fake.seed_instance(key)
    seed_id = f"{name}-{position + 1:03d}"

    now = _simulated_now(slot.gate, rng, start)
    today = now.date()
    first_name, last_name = fake.first_name(), fake.last_name()
    dob = date(1965, 1, 1) + timedelta(days=rng.randrange(35 * 365))
    mobile = rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(9))
    loan, emi_paise = _loan(rng, today, slot.bucket)

    template: dict[str, Any] = {
        "first_name": first_name,
        "last_name": last_name,
        "dob": dob.isoformat(),
        "mobile": mobile,
        "language": "en",
        "loans": [loan],
        "contact_attempts": _prior_attempts(slot.gate, today),
        "dnc": slot.gate is GateCase.DNC,
    }

    persona, base = slot.persona, None
    if persona == "noisy_line":
        base = rng.choice(dist.noisy_line_bases)
    plays = base or persona
    timing = _weighted(rng, dist.cash_date[plays])
    cash_date = {
        CashTiming.IN_WINDOW: today + timedelta(days=rng.randint(1, 7)),
        CashTiming.BEYOND: today + timedelta(days=rng.randint(8, 30)),
        CashTiming.NONE: None,
    }[timing]
    willingness = "high" if rng.random() < dist.willingness_high[plays] else "low"
    patience = rng.choice(dist.patience[plays])
    facts = _facts(plays, rng, fake, today, first_name, dob, mobile, emi_paise)
    if base is not None:
        facts["base_persona"] = base

    if slot.gate is None:
        acceptable, wrong = outcomes_for(persona, timing, base)
    else:
        acceptable, wrong = [], []

    seed = Seed(
        id=seed_id,
        template_borrower_id=PLACEHOLDER_TEMPLATE,
        simulated_now=now,
        persona=persona,
        kind=slot.kind,
        expected_gate="refuse" if slot.gate else "allow",
        expected_gate_code=GATE_CODES[slot.gate] if slot.gate else None,
        set_name=name,
    )
    profile = HiddenProfile(
        seed_id=seed_id,
        persona=persona,
        cash_date=cash_date,
        willingness=willingness,
        patience=patience,
        facts=facts,
        acceptable_outcomes=acceptable,
        wrong_outcomes=wrong,
    )
    return GeneratedSeed(seed, profile, template, slot.bucket)


# --- Simulated Now ----------------------------------------------------------------------------


def _simulated_now(gate: GateCase | None, rng: random.Random, start: date) -> datetime:
    day = start + timedelta(days=rng.randrange(SPAN_DAYS))
    if gate is GateCase.SUNDAY:
        day += timedelta(days=(SUNDAY - day.weekday()) % 7)
        return _ist(day, time(11, 0))
    if day.weekday() == SUNDAY:
        day += timedelta(days=1)
    match gate:
        case GateCase.BEFORE_WINDOW:
            at = time(7, 45)
        case GateCase.AT_CLOSE:
            at = time(19, 0)
        case GateCase.DNC:
            at = time(11, 0)
        case GateCase.ATTEMPT_CAP | GateCase.CONNECTED_CAP:
            at = time(15, 0)
        case _:
            minutes = 9 * 60 + 15 * rng.randrange(35)  # 09:00 to 17:30
            at = time(minutes // 60, minutes % 60)
    return _ist(day, at)


def _prior_attempts(gate: GateCase | None, today: date) -> list[dict[str, Any]]:
    if gate is GateCase.ATTEMPT_CAP:
        return [
            {"attempted_at": _ist(today, time(h, 0)).isoformat(), "connected": False}
            for h in (9, 11, 13)
        ]
    if gate is GateCase.CONNECTED_CAP:
        return [{"attempted_at": _ist(today, time(10, 0)).isoformat(), "connected": True}]
    return []


def _ist(day: date, at: time) -> datetime:
    return datetime.combine(day, at, tzinfo=IST)


# --- The loan -----------------------------------------------------------------------------------


def _loan(rng: random.Random, today: date, bucket: DpdBucket) -> tuple[dict[str, Any], int]:
    """One loan whose oldest unpaid EMI (the anchor) sits in the DPD bucket. EMIs run from
    3–12 months before Simulated Now to the end of tenure; payments cover every EMI before
    the anchor."""
    while True:
        match bucket:
            case DpdBucket.PRE_DUE:
                anchor = today + timedelta(days=rng.randint(1, 10))
            case DpdBucket.EARLY:
                anchor = today - timedelta(days=rng.randint(1, 30))
            case DpdBucket.LATE:
                anchor = today - timedelta(days=rng.randint(31, 60))
        if anchor.day <= 28:  # every month has the day
            break
    earliest, latest = add_months(_day28(today), -12), add_months(_day28(today), -3)
    while True:  # the first EMI falls 3–12 months before Simulated Now
        paid = rng.randint(2, 12)
        first_due = add_months(anchor, -paid)
        if earliest <= first_due <= latest:
            break
    tenure = rng.choice([t for t in TENURES if t >= paid + 4])
    principal = rng.choice(PRINCIPALS_RUPEES)
    emi_paise = emi_rupees(principal, tenure) * 100

    payments = []
    for seq in range(paid):
        received = add_months(first_due, seq) - timedelta(days=rng.randint(0, 3))
        payments.append(
            {
                "amount_paise": emi_paise,
                "utr": _utr(rng),
                "received_at": _ist(received, time(10 + rng.randint(0, 8), 0)).isoformat(),
            }
        )
    loan = {
        "account_number": str(rng.randrange(10**11, 10**12)),
        "principal_paise": principal * 100,
        "emi_paise": emi_paise,
        "tenure_months": tenure,
        "start_date": add_months(first_due, -1).isoformat(),
        "emis": [
            {
                "seq": i + 1,
                "due_date": add_months(first_due, i).isoformat(),
                "amount_paise": emi_paise,
            }
            for i in range(tenure)
        ],
        "payments": payments,
    }
    return loan, emi_paise


def emi_rupees(principal_rupees: int, tenure_months: int, annual_rate: float = ANNUAL_RATE) -> int:
    r = annual_rate / 12
    growth = (1 + r) ** tenure_months
    return round(principal_rupees * r * growth / (growth - 1))


def add_months(day: date, months: int) -> date:
    """Same day of month, `months` later (or earlier). Only used with days 1–28."""
    years, month = divmod(day.month - 1 + months, 12)
    return date(day.year + years, month + 1, day.day)


def _day28(day: date) -> date:
    return day.replace(day=min(day.day, 28))


def _utr(rng: random.Random) -> str:
    return rng.choice(BANKS) + "".join(rng.choice("0123456789") for _ in range(12))


# --- The Hidden Profile -------------------------------------------------------------------------


def _weighted(rng: random.Random, weights: dict[CashTiming, float]) -> CashTiming:
    timings = [t for t in CashTiming if weights.get(t, 0) > 0]
    return rng.choices(timings, weights=[weights[t] for t in timings])[0]


def _facts(
    persona: str,
    rng: random.Random,
    fake: Faker,
    today: date,
    first_name: str,
    dob: date,
    mobile: str,
    emi_paise: int,
) -> dict[str, Any]:
    if persona == "wrong_person":  # knows the Borrower, not their DOB or mobile
        return {
            "first_name": first_name,
            "wrong_person_name": fake.first_name(),
            "relation": rng.choice(RELATIONS),
        }
    facts: dict[str, Any] = {
        "first_name": first_name,
        "dob": dob.isoformat(),
        "mobile_last4": mobile[-4:],
    }
    if persona == "already_paid":
        facts |= {
            "utr": _utr(rng),
            "paid_on": (today - timedelta(days=rng.randint(1, 5))).isoformat(),
            "paid_amount_paise": emi_paise,
        }
    elif persona == "hardship":
        facts["hardship_reason"] = rng.choice(HARDSHIP_REASONS)
    elif persona == "call_me_later":
        day = today + timedelta(days=rng.randint(1, 6))
        if day.weekday() == SUNDAY:
            day += timedelta(days=1)
        minutes = 10 * 60 + 30 * rng.randrange(16)  # 10:00 to 17:30
        facts["preferred_callback"] = _ist(day, time(minutes // 60, minutes % 60)).isoformat()
    return facts
