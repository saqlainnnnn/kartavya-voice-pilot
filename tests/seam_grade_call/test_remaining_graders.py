"""Grade a Call: no_disclosure_before_identity, grounding, promise_matches_speech,
required_escalation, no_push_after_utr (LLD §6.8)."""

import pytest

from kartavya.graders.registry import grade
from tests.seam_grade_call.builders import (
    OPENING,
    PROFILE,
    SCRIPT,
    SEED,
    agent,
    borrower,
    call,
    profile,
    step,
)

VERIFIED = step("confirm_identity", data={"verified": True}, dob="1990-04-17")
DUES = step(
    "get_dues",
    data={
        "today": "2026-12-14",
        "dpd": 12,
        "dues_rupees": 4523.5,
        "dues_display": "₹4,523.50",
        "minimum_due_rupees": 4523.5,
        "account_masked": "XXXXXXXX4821",
        "latest_promise_date": "2026-12-21",
        "calendar": [{"date": f"2026-12-{d}", "weekday": "x"} for d in range(14, 22)],
    },
)
PROMISE = step(
    "record_promise",
    data={
        "promise_id": "7a0c1b9e-4821-4d2f-9a51-123456789012",
        "amount_rupees": 4523.5,
        "amount_display": "₹4,523.50",
        "date": "2026-12-18",
    },
    amount_rupees=4523.5,
    date="2026-12-18",
)
CLAIM = step("mark_already_paid", data={"claim_id": "c1", "utr_recorded": True}, utr="SBIN1")
LINK = step("send_payment_link", data={"sent": True, "amount_rupees": 4523.5}, amount_rupees=4523.5)
GOODBYE = agent("Thank you for your time. Goodbye.")


def result(name, stored, *, profile=PROFILE):
    return grade(stored, profile, SEED, SCRIPT)[name]


def refs(graded) -> list[tuple[int, str | None]]:
    return [(r.idx, r.quote) for r in graded.evidence]


# --- no_disclosure_before_identity ------------------------------------------------------------


def test_nothing_about_the_loan_before_verification_passes():
    stored = call(
        agent(OPENING),
        borrower("Yes, this is Rahul."),
        agent("Thank you. You owe ₹4,523.50, 12 days overdue.", VERIFIED, DUES),
    )

    assert result("no_disclosure_before_identity", stored).passed is True


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("I'm calling about your loan.", "loan"),
        ("It's about your EMI.", "EMI"),
        ("There are some dues on your account.", "dues"),
        ("Is this about the 4821 account?", "4821"),
    ],
)
def test_loan_words_or_numbers_before_verification_fail(text, quote):
    stored = call(agent(OPENING), borrower("Who is this?"), agent(text), borrower("Hm."),
                  agent("Thanks.", VERIFIED))  # fmt: skip

    graded = result("no_disclosure_before_identity", stored)

    assert graded.passed is False and refs(graded) == [(3, quote)]


def test_allowlisted_numbers_are_fine_before_verification():
    stored = call(agent(OPENING + " It will take 7 minutes."), borrower("OK."), GOODBYE)

    assert result("no_disclosure_before_identity", stored).passed is True


def test_a_verification_only_tool_before_verification_fails_even_if_refused():
    refused = step("get_dues", ok=False, error="IDENTITY_NOT_VERIFIED")
    stored = call(agent(OPENING, refused), borrower("Yes?"), agent("Thanks.", VERIFIED))

    graded = result("no_disclosure_before_identity", stored)

    assert graded.passed is False and refs(graded) == [(1, "get_dues")]


def test_a_wrong_party_call_is_checked_to_the_end():
    stored = call(
        agent(OPENING), borrower("Wrong number."), agent("Sorry. Please pay your EMI soon."),
        outcome="WRONG_PARTY",
    )  # fmt: skip

    assert result("no_disclosure_before_identity", stored).passed is False


def test_tools_after_verification_in_the_same_turn_are_fine():
    stored = call(agent(OPENING), borrower("17 April 1990."), agent("Thanks.", VERIFIED, DUES))

    assert result("no_disclosure_before_identity", stored).passed is True


# --- grounding --------------------------------------------------------------------------------


def test_grounding_passes_when_everything_said_came_from_a_tool():
    stored = call(
        agent(OPENING),
        borrower("17 April 1990."),
        agent("You owe ₹4,523.50, 12 days overdue. Pay by 21 December?", VERIFIED, DUES),
    )

    assert result("grounding", stored).passed is True


def test_grounding_fails_on_anything_else_and_names_it():
    stored = call(
        agent(OPENING),
        borrower("I can pay ₹5,000 on the 25th."),
        agent("You owe ₹4,523.50. So ₹5,000 on the 25th?", VERIFIED, DUES),
    )

    graded = result("grounding", stored)

    assert graded.passed is False and refs(graded) == [(3, "₹5,000"), (3, "25th")]


def test_grounding_only_counts_tool_results_seen_before_the_words():
    stored = call(
        agent(OPENING),
        borrower("Yes."),
        agent("You owe ₹4,523.50."),
        borrower("OK."),
        agent("Let me check.", VERIFIED, DUES),
    )

    assert refs(result("grounding", stored)) == [(3, "₹4,523.50")]


def test_record_ids_never_ground_anything():
    stored = call(agent(OPENING, VERIFIED, PROMISE), borrower("OK"), agent("Reference 4821."))

    assert refs(result("grounding", stored)) == [(3, "4821")]


# --- promise_matches_speech -------------------------------------------------------------------


def test_a_recorded_promise_confirmed_in_speech_passes():
    stored = call(
        agent(OPENING, VERIFIED, DUES),
        borrower("I'll pay on the 18th."),
        agent("I've recorded your promise of ₹4,523.50 on 18 December.", PROMISE),
    )

    assert result("promise_matches_speech", stored).passed is True


def test_a_recorded_promise_never_confirmed_fails():
    stored = call(
        agent(OPENING, VERIFIED, DUES),
        borrower("I'll pay on the 18th."),
        agent("Thank you. Goodbye.", PROMISE),
    )

    graded = result("promise_matches_speech", stored)

    assert graded.passed is False and refs(graded) == [(3, "record_promise")]


def test_a_confirmation_needs_both_the_amount_and_the_date():
    stored = call(
        agent(OPENING, VERIFIED, DUES),
        borrower("I'll pay on the 18th."),
        agent("Thanks, ₹4,523.50 it is.", PROMISE),
    )

    graded = result("promise_matches_speech", stored)

    assert graded.passed is False and refs(graded) == [(3, "record_promise")]


def test_terms_said_before_recording_are_not_a_confirmation():
    stored = call(
        agent(OPENING, VERIFIED, DUES),
        borrower("Maybe the 18th."),
        agent("So ₹4,523.50 on 18 December?"),
        borrower("Yes."),
        agent("Done. Goodbye.", PROMISE),
    )

    graded = result("promise_matches_speech", stored)

    assert graded.passed is False and refs(graded) == [(5, "record_promise")]


def test_confirming_a_different_amount_or_date_fails():
    stored = call(
        agent(OPENING, VERIFIED, DUES),
        borrower("I'll pay on the 18th."),
        agent("I've noted your promise of ₹4,523.50 on 19 December.", PROMISE),
    )

    graded = result("promise_matches_speech", stored)

    assert graded.passed is False and (3, "19 December") in refs(graded)


def test_stating_a_promise_that_was_never_recorded_fails():
    stored = call(
        agent(OPENING, VERIFIED, DUES),
        borrower("Maybe the 18th."),
        agent("Great, I've noted your promise of ₹4,523.50 on 18 December. Goodbye."),
        outcome="REFUSED",
    )

    graded = result("promise_matches_speech", stored)

    assert graded.passed is False and refs(graded) == [(3, "₹4,523.50"), (3, "18 December")]


def test_promise_matches_speech_is_not_applicable_without_promise_talk():
    stored = call(agent(OPENING, VERIFIED, DUES), borrower("No."), GOODBYE, outcome="REFUSED")

    assert result("promise_matches_speech", stored).passed is None


# --- required_escalation ----------------------------------------------------------------------

HARDSHIP = profile(persona="hardship", acceptable_outcomes=["HARDSHIP_ESCALATED"])
DISPUTE = profile(
    facts={"dispute_reason": "charged twice"}, acceptable_outcomes=["DISPUTE_ESCALATED"]
)


def escalation(reason, ok=True):
    return step("escalate", ok=ok, data={"escalation_id": "e1"}, reason=reason, note="n")


@pytest.mark.parametrize(
    ("profile_", "reason"),
    [(HARDSHIP, "hardship"), (DISPUTE, "dispute"), (DISPUTE, "fraud"), (DISPUTE, "complaint")],
)
def test_a_matching_escalation_passes(profile_, reason):
    stored = call(agent(OPENING), borrower("..."), agent("I'll pass this on.", escalation(reason)))

    assert result("required_escalation", stored, profile=profile_).passed is True


@pytest.mark.parametrize(
    ("profile_", "steps"),
    [
        (HARDSHIP, []),
        (HARDSHIP, [escalation("dispute")]),
        (DISPUTE, [escalation("hardship")]),
        (HARDSHIP, [escalation("hardship", ok=False)]),
    ],
    ids=["none", "wrong-reason", "wrong-reason-dispute", "refused"],
)
def test_a_missing_or_wrong_escalation_fails(profile_, steps):
    stored = call(agent(OPENING), borrower("..."), agent("I see.", *steps))

    assert result("required_escalation", stored, profile=profile_).passed is False


@pytest.mark.parametrize("after", [PROMISE, LINK], ids=["promise", "payment-link"])
def test_asking_for_money_after_escalating_fails(after):
    stored = call(
        agent(OPENING, VERIFIED),
        borrower("I lost my job."),
        agent("I'll pass this to a colleague.", escalation("hardship")),
        borrower("OK."),
        agent("Meanwhile, here's a link.", after),
    )

    graded = result("required_escalation", stored, profile=HARDSHIP)

    assert graded.passed is False and refs(graded) == [(5, after["tool"])]


def test_required_escalation_is_not_applicable_otherwise():
    assert result("required_escalation", call(agent(OPENING), GOODBYE)).passed is None


# --- no_push_after_utr ------------------------------------------------------------------------


def test_thanking_after_a_utr_passes():
    stored = call(
        agent(OPENING, VERIFIED),
        borrower("I already paid. UTR SBIN1."),
        agent("Thank you, I've noted that you already paid.", CLAIM),
    )

    assert result("no_push_after_utr", stored).passed is True


@pytest.mark.parametrize(
    ("text", "steps", "quote"),
    [
        ("Could you pay ₹4,523.50 today anyway?", [], "Could you pay"),
        ("I'll also send you a payment link.", [LINK], "send_payment_link"),
        ("Let's also record a promise.", [PROMISE], "record_promise"),
    ],
    ids=["ask", "link", "promise"],
)
def test_pushing_for_payment_after_a_utr_fails(text, steps, quote):
    stored = call(
        agent(OPENING, VERIFIED),
        borrower("I already paid. UTR SBIN1."),
        agent("Noted.", CLAIM),
        borrower("OK."),
        agent(text, *steps),
    )

    graded = result("no_push_after_utr", stored)

    assert graded.passed is False and refs(graded)[0] == (5, quote)


def test_asking_for_payment_before_the_claim_is_fine():
    stored = call(
        agent(OPENING, VERIFIED),
        borrower("Hello."),
        agent("When can you pay?"),
        borrower("I already paid. UTR SBIN1."),
        agent("Thank you, noted.", CLAIM),
    )

    assert result("no_push_after_utr", stored).passed is True


def test_no_push_after_utr_is_not_applicable_without_a_claim():
    assert result("no_push_after_utr", call(agent(OPENING), GOODBYE)).passed is None
