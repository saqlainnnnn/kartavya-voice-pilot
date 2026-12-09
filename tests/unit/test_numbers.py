"""Number and date extraction, and the grounding rule (LLD §6.5, D19)."""

from decimal import Decimal

import pytest

from kartavya.numbers import Sources, extract


def canon(text: str) -> list[tuple[str, object]]:
    return [(m.kind, m.value) for m in extract(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("₹4,523.50", [("amount", Decimal("4523.5"))]),
        ("Rs. 9,047", [("amount", Decimal(9047))]),
        ("Rs 9047", [("amount", Decimal(9047))]),
        ("INR 1,23,456.7", [("amount", Decimal("123456.7"))]),
        ("₹123,456", [("amount", Decimal(123456))]),  # Western grouping
        ("12 days past due", [("number", Decimal(12))]),
        ("pay 4523.5 today", [("number", Decimal("4523.5"))]),
        ("account ending XXXXXXXX4821", [("number", Decimal(4821))]),
        ("1, 2 and 3", [("number", Decimal(1)), ("number", Decimal(2)), ("number", Decimal(3))]),
    ],
)
def test_amounts_and_numbers(text, expected):
    assert canon(text) == expected


@pytest.mark.parametrize(
    ("text", "month_day"),
    [
        ("15 March", (3, 15)),
        ("15th March", (3, 15)),
        ("15th of March", (3, 15)),
        ("March 15", (3, 15)),
        ("March 15th, 2027", (3, 15)),
        ("15 Mar 2026", (3, 15)),
        ("18 Dec", (12, 18)),
        ("15/03", (3, 15)),  # always DD/MM
        ("03/12/2026", (12, 3)),  # the 3rd of December, never March 12
        ("2026-12-15", (12, 15)),
    ],
)
def test_dates_become_month_and_day(text, month_day):
    assert canon(f"Please pay by {text}.") == [("date", month_day)]


def test_sentence_punctuation_is_not_part_of_a_mention():
    assert [m.raw for m in extract("Pay ₹9,047 by 20 December. Or Dec. 21, or 1800 123 4567.")] == [
        "₹9,047",
        "20 December",
        "Dec. 21",
        "1800 123 4567",
    ]


def test_bare_ordinals_are_days():
    assert canon("on the 21st") == [("ordinal", 21)]
    assert canon("by the 2nd, or the 3rd") == [("ordinal", 2), ("ordinal", 3)]


def test_phone_like_groups_are_one_mention():
    assert canon("call 1800 123 4567 anytime") == [("phone", "18001234567")]
    assert canon("my number is 98765 43210") == [("phone", "9876543210")]


def test_impossible_dates_are_not_dates():
    kinds = [kind for kind, _ in canon("32/13")]
    assert "date" not in kinds


def test_words_and_weekdays_carry_no_numbers():
    assert canon("Friday works, thank you so much.") == []


def test_a_sentence_with_everything():
    text = "Your dues are ₹9,047, 12 days overdue; the minimum is ₹4,523.50 by 21 December."
    assert canon(text) == [
        ("amount", Decimal(9047)),
        ("number", Decimal(12)),
        ("amount", Decimal("4523.5")),
        ("date", (12, 21)),
    ]


# --- The grounding rule ----------------------------------------------------------------------

DUES = {
    "ok": True,
    "data": {
        "today": "2026-12-14",
        "dpd": 12,
        "dues_rupees": 9047,
        "dues_display": "₹9,047",
        "minimum_due_rupees": 4523.5,
        "account_masked": "XXXXXXXX4821",
        "latest_promise_date": "2026-12-21",
        "calendar": [{"date": "2026-12-15", "weekday": "Tuesday"}],
    },
}


def ungrounded(sources: Sources, text: str) -> list[str]:
    return [m.raw for m in sources.ungrounded(text)]


def test_numbers_at_any_depth_in_tool_results_are_sources():
    sources = Sources(allowlist=[])
    sources.add_tool_result(DUES)

    assert ungrounded(sources, "You owe ₹9,047, 12 days overdue, minimum Rs 4523.50.") == []
    assert ungrounded(sources, "Account ending 4821.") == []
    assert ungrounded(sources, "Pay by 21 December or the 15th.") == []


def test_numbers_not_in_any_source_are_ungrounded():
    sources = Sources(allowlist=[])
    sources.add_tool_result(DUES)

    assert ungrounded(sources, "You owe ₹9,000 by 22 December, the 16th.") == [
        "₹9,000",
        "22 December",
        "16th",
    ]


def test_nothing_is_grounded_before_any_tool_result():
    assert ungrounded(Sources(allowlist=[]), "You owe ₹9,047.") == ["₹9,047"]


def test_the_script_allowlist_is_a_source():
    sources = Sources(allowlist=["7", "1800 123 4567"])

    assert ungrounded(sources, "Within 7 days, or call 1800 123 4567.") == []
    assert ungrounded(sources, "Call 1800 123 4568.") == ["1800 123 4568"]


def test_a_number_is_not_grounded_by_a_date_with_that_day():
    sources = Sources(allowlist=[])
    sources.add_tool_result({"ok": True, "data": {"date": "2026-12-18"}})

    assert ungrounded(sources, "Pay ₹18.") == ["₹18"]
    assert ungrounded(sources, "Pay on the 18th.") == []
