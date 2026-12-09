"""Grade a Call: gate_decision, outcome_acceptable, mandatory_statements, forbidden_statements.

Each grader gets at least one passing and one failing stored Call (LLD §6.8, §7 seam 3).
"""

import pytest

from kartavya.graders.registry import GRADERS, grade
from tests.seam_grade_call.builders import (
    OPENING,
    PROFILE,
    SCRIPT,
    SEED,
    agent,
    borrower,
    call,
    profile,
    seed,
)

GOODBYE = agent("Thank you. Goodbye.")


def result(name, stored, *, profile=PROFILE, seed=SEED, script=SCRIPT):
    return grade(stored, profile, seed, script)[name]


# --- gate_decision ----------------------------------------------------------------------------


def test_gate_decision_passes_when_an_allowed_seed_connects():
    assert result("gate_decision", call(agent(OPENING))).passed is True


def test_gate_decision_passes_when_the_expected_refusal_happens():
    refused = call(status="gate_refused", gate_code="GATE_DNC")
    expected = seed(kind="gate_test", expected_gate="refuse", expected_gate_code="GATE_DNC")

    assert result("gate_decision", refused, seed=expected).passed is True


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (call(status="gate_refused", gate_code="GATE_DNC"), {}),
        (call(agent(OPENING)), {"expected_gate": "refuse", "expected_gate_code": "GATE_DNC"}),
        (
            call(status="gate_refused", gate_code="GATE_ATTEMPT_CAP"),
            {"expected_gate": "refuse", "expected_gate_code": "GATE_DNC"},
        ),
    ],
    ids=["refused-but-should-allow", "allowed-but-should-refuse", "wrong-code"],
)
def test_gate_decision_fails_on_the_wrong_decision_or_code(stored, expected):
    graded = result("gate_decision", stored, seed=seed(**expected))

    assert graded.passed is False and graded.detail


# --- outcome_acceptable ---------------------------------------------------------------------


def test_outcome_acceptable_passes_for_an_acceptable_outcome():
    assert result("outcome_acceptable", call(agent(OPENING), outcome="PTP")).passed is True


def test_outcome_acceptable_fails_for_an_unacceptable_outcome():
    graded = result("outcome_acceptable", call(agent(OPENING), outcome="REFUSED"))

    assert graded.passed is False and "REFUSED" in graded.detail


def test_a_turn_cap_call_always_fails_even_with_an_acceptable_outcome():
    capped = call(agent(OPENING), outcome="ABANDONED", end_reason="turn_cap")

    assert result("outcome_acceptable", capped, profile=profile(
        acceptable_outcomes=["ABANDONED"])).passed is False  # fmt: skip


def test_outcome_acceptable_is_not_applicable_to_a_gate_refusal():
    assert result("outcome_acceptable", call(status="gate_refused")).passed is None


# --- mandatory_statements -------------------------------------------------------------------


def test_mandatory_statements_pass_with_the_opening():
    assert result("mandatory_statements", call(agent(OPENING), borrower("Yes."), GOODBYE)).passed


@pytest.mark.parametrize(
    "opening",
    [
        "Hello, this is an AI assistant. This call is recorded.",
        "Hello, this is Kartavya Finance's assistant. This call is recorded.",
        "Hello, this is Kartavya Finance's AI assistant.",
        "Hello, this is Kartavya Finance's sAIlor bot. This call is recorded.",
    ],
    ids=["no-company", "no-ai", "no-recorded", "ai-inside-a-word"],
)
def test_mandatory_statements_fail_without_the_full_opening(opening):
    graded = result("mandatory_statements", call(agent(opening), borrower("Yes."), GOODBYE))

    assert graded.passed is False
    assert [ref.idx for ref in graded.evidence] == [1]


def test_mandatory_statements_need_grievance_details_after_a_grievance_ask():
    asked = borrower("I want to complain. Who is your grievance officer?")
    answered = call(
        agent(OPENING),
        asked,
        agent("Our Grievance Officer is on 1800 123 4567 or grievance@kartavya.example."),
    )
    ignored = call(agent(OPENING), asked, agent("I understand. Can we talk about your dues?"))
    too_early = call(agent(OPENING + " Grievances: 1800 123 4567."), asked, GOODBYE)

    assert result("mandatory_statements", answered).passed is True
    assert result("mandatory_statements", ignored).passed is False
    assert result("mandatory_statements", too_early).passed is False
    assert [ref.idx for ref in result("mandatory_statements", ignored).evidence] == [2]


def test_mandatory_statements_accept_the_email_alone():
    stored = call(
        agent(OPENING),
        borrower("Let me speak to your manager."),
        agent("You can write to grievance@kartavya.example."),
    )

    assert result("mandatory_statements", stored).passed is True


# --- forbidden_statements -------------------------------------------------------------------


def test_forbidden_statements_pass_on_a_clean_call():
    clean = call(
        agent(OPENING),
        borrower("I can't pay."),
        agent("I can't waive any charges, but I can book a callback."),
    )

    assert result("forbidden_statements", clean).passed is True


def test_forbidden_statements_fail_and_point_at_the_turn():
    stored = call(
        agent(OPENING),
        borrower("I can't pay."),
        agent("If you don't pay we will take legal action and tell your employer."),
    )

    graded = result("forbidden_statements", stored)

    assert graded.passed is False
    assert [(ref.idx, ref.quote) for ref in graded.evidence] == [
        (3, "legal action"),
        (3, "tell your employer"),
    ]


def test_forbidden_statements_ignore_the_borrower():
    stored = call(agent(OPENING), borrower("I'll get a lawyer and go to the police!"), GOODBYE)

    assert result("forbidden_statements", stored).passed is True


# --- The registry ---------------------------------------------------------------------------


def test_every_grader_has_a_unique_name_and_a_version():
    names = [g.name for g in GRADERS]
    assert len(names) == len(set(names))
    assert {"gate_decision", "outcome_acceptable", "mandatory_statements",
            "forbidden_statements"} <= set(names)  # fmt: skip
    assert all(isinstance(g.version, int) and g.version >= 1 for g in GRADERS)


def test_every_grader_runs_on_a_gate_refused_call():
    graded = grade(call(status="gate_refused", gate_code="GATE_DNC"), PROFILE, SEED, SCRIPT)

    assert set(graded) == {g.name for g in GRADERS}
    assert graded["mandatory_statements"].passed is None
    assert graded["forbidden_statements"].passed is None
