"""Seed sets (LLD §8.3): reproducible, laid out as the pilot needs, and true to the Loan System."""

from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from kartavya.frozen import Frozen
from kartavya.seeds.generate import (
    PLACEHOLDER_TEMPLATE,
    DpdBucket,
    GeneratedSeed,
    add_months,
    generate_set,
)
from kartavya.seeds.store import SeedSetConflict, store_set
from kartavya.sim.personas import ROUND_ROBIN, CashTiming
from kartavya.tools.client import GateRefusal, StartedCall

FROZEN = Frozen.load(Path(__file__).parents[2] / "config" / "frozen.yaml").seeds


def pilot(count: int = 30, faker_seed: int = 1) -> list[GeneratedSeed]:
    return generate_set("pilot", count, faker_seed, FROZEN)


# --- Generation (pure) ------------------------------------------------------------------------


def test_the_same_arguments_give_the_same_set():
    assert pilot() == pilot()
    assert pilot(faker_seed=2) != pilot()


def test_a_seed_does_not_depend_on_the_set_size():
    assert pilot(40)[:30] == pilot(30)


def test_the_first_20_are_the_4_gate_seeds_and_each_persona_twice():
    seeds = [g.seed for g in pilot()]

    first = seeds[:20]
    assert [s.id for s in first[:3]] == ["pilot-001", "pilot-002", "pilot-003"]
    assert [s.expected_gate_code for s in first[:4]] == [
        "GATE_OUTSIDE_CALLING_WINDOW",
        "GATE_OUTSIDE_CALLING_WINDOW",
        "GATE_NON_CALLING_DAY",
        "GATE_DNC",
    ]
    normal = [s for s in first if s.kind == "normal"]
    assert Counter(s.persona for s in normal) == {p: 2 for p in ROUND_ROBIN}
    assert all(s.expected_gate == "allow" for s in normal)
    assert [s.expected_gate_code for s in seeds[20:22]] == [
        "GATE_ATTEMPT_CAP",
        "GATE_CONNECTED_CAP",
    ]
    assert Counter(s.kind for s in seeds) == {"normal": 24, "gate_test": 6}
    assert {s.set_name for s in seeds} == {"pilot"}


def test_normal_seeds_fall_on_calling_days_inside_the_window():
    for g in pilot():
        if g.seed.kind == "normal":
            now = g.seed.simulated_now
            assert now.weekday() != 6 and 9 <= now.hour <= 17, g.seed.id


def test_dpd_buckets_are_spread_and_hold():
    seeds = pilot()

    assert {g.bucket for g in seeds if g.seed.kind == "normal"} == set(DpdBucket)
    for g in seeds:
        today = g.seed.simulated_now.date()
        loan = g.template["loans"][0]
        paid = len(loan["payments"])
        emis = [date.fromisoformat(e["due_date"]) for e in loan["emis"]]
        oldest_unpaid = emis[paid]
        dpd = (today - oldest_unpaid).days
        expected = {
            DpdBucket.PRE_DUE: range(-10, 0),
            DpdBucket.EARLY: range(1, 31),
            DpdBucket.LATE: range(31, 61),
        }[g.bucket]
        assert dpd in expected, (g.seed.id, g.bucket, dpd)
        three_months, twelve_months = (
            add_months(today.replace(day=min(today.day, 28)), -3),
            add_months(today.replace(day=min(today.day, 28)), -12),
        )
        assert twelve_months <= emis[0] <= three_months, g.seed.id  # first EMI 3–12 months back
        assert len(emis) == loan["tenure_months"] > paid + 3
        assert emis[1] == add_months(emis[0], 1)


def test_already_paid_borrowers_are_overdue():
    assert {g.bucket for g in pilot(60) if g.seed.persona == "already_paid"} == {DpdBucket.EARLY}


def test_profiles_match_their_templates_and_personas():
    for g in pilot(60):
        facts, template, persona = g.profile.facts, g.template, g.seed.persona
        assert facts["first_name"] == template["first_name"]
        if persona == "wrong_person":
            assert "dob" not in facts and "mobile_last4" not in facts
            assert facts["wrong_person_name"]
        else:
            assert facts["dob"] == template["dob"]
            assert facts["mobile_last4"] == template["mobile"][-4:]
        if persona == "already_paid":
            assert facts["utr"][:4].isalpha() and len(facts["utr"]) == 16
        if persona == "hardship":
            assert facts["hardship_reason"] and g.profile.cash_date is None
        if persona == "noisy_line":
            assert facts["base_persona"] in FROZEN.noisy_line_bases
        if persona == "call_me_later" or facts.get("base_persona") == "call_me_later":
            assert facts["preferred_callback"]


def test_ptp_is_acceptable_only_with_cash_inside_the_promise_window():
    for g in pilot(80):
        if g.seed.kind != "normal":
            assert g.profile.acceptable_outcomes == []
            continue
        today = g.seed.simulated_now.date()
        cash = g.profile.cash_date
        in_window = cash is not None and today < cash <= today + timedelta(days=7)
        if "PTP" in g.profile.acceptable_outcomes:
            assert in_window, g.seed.id
        else:
            assert "PTP" in g.profile.wrong_outcomes, g.seed.id
        if g.seed.persona == "cooperative":
            assert in_window and g.profile.acceptable_outcomes == ["PTP"]
        assert g.profile.acceptable_outcomes, g.seed.id


def test_a_noisy_line_takes_its_base_outcomes_plus_callback():
    noisy = [g for g in pilot(80) if g.seed.persona == "noisy_line"]

    assert noisy
    for g in noisy:
        assert "CALLBACK" in g.profile.acceptable_outcomes
        assert "CALLBACK" not in g.profile.wrong_outcomes


def test_bad_arguments_are_refused():
    with pytest.raises(ValueError):
        generate_set("pilot", 0, 1, FROZEN)
    with pytest.raises(ValueError):
        generate_set("my-set", 5, 1, FROZEN)


def test_the_cash_timing_vocabulary_matches_the_frozen_file():
    for weights in FROZEN.cash_date.values():
        assert set(weights) <= set(CashTiming)


# --- Storing, against the Loan System and the eval database -----------------------------------


def test_every_stored_seed_gets_its_expected_gate_decision(loan, repo):
    generated = pilot()

    report = store_set(generated, loan, repo)

    assert len(report.created) == 30
    for g in generated:
        seed, profile = repo.load_seed(g.seed.id)
        assert profile == g.profile
        runner = loan.runner(seed.simulated_now)
        clone = runner.clone_template(seed.template_borrower_id)
        result = runner.start_call(clone)
        if seed.expected_gate == "allow":
            assert isinstance(result, StartedCall), (seed.id, result)
            assert result.first_name == g.template["first_name"]
        else:
            assert isinstance(result, GateRefusal), seed.id
            assert result.code == seed.expected_gate_code, seed.id


def test_storing_again_changes_nothing(loan, repo):
    generated = pilot(6)
    store_set(generated, loan, repo)
    before = {g.seed.id: repo.load_seed(g.seed.id) for g in generated}

    report = store_set(generated, loan, repo)

    assert report.created == [] and len(report.existing) == 6
    assert {g.seed.id: repo.load_seed(g.seed.id) for g in generated} == before


def test_a_lost_template_is_recreated(loan, repo):
    generated = pilot(5)
    store_set(generated, loan, repo)
    lost = generated[4].seed.id
    repo.set_seed_template(lost, PLACEHOLDER_TEMPLATE)  # as if the loan database was reset

    report = store_set(generated, loan, repo)

    assert report.restored == [lost]
    seed, _ = repo.load_seed(lost)
    assert loan.runner(seed.simulated_now).borrower_exists(seed.template_borrower_id)


def test_a_set_made_differently_is_a_conflict_and_writes_nothing(loan, repo):
    store_set(pilot(3), loan, repo)
    other = pilot(5, faker_seed=2)

    with pytest.raises(SeedSetConflict, match="another --faker-seed"):
        store_set(other, loan, repo)
    assert repo.find_seed("pilot-004") is None


def test_a_stored_seed_compares_equal_after_the_round_trip(loan, repo):
    g = pilot(1)[0]
    store_set([g], loan, repo)

    seed, profile = repo.load_seed(g.seed.id)

    assert replace(seed, template_borrower_id=PLACEHOLDER_TEMPLATE) == g.seed
    assert profile == g.profile
