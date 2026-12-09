"""Money is integer paise; rupees exist only at the edges (LLD §4.1, D11)."""

from decimal import Decimal

import pytest

from kartavya_common.money import Money


@pytest.mark.parametrize(
    ("rupees", "paise"),
    [
        ("4523.50", 452350),
        ("4523.5", 452350),
        ("9047", 904700),
        (4523.5, 452350),
        (9047, 904700),
        (Decimal("0.01"), 1),
        ("0.1", 10),
        (0.29, 29),
    ],
)
def test_from_rupees(rupees, paise):
    assert Money.from_rupees(rupees) == paise


@pytest.mark.parametrize(
    "rupees", ["4523.505", 4523.505, "1e-3", "abc", "", "NaN", "Infinity", True]
)
def test_from_rupees_refuses_sub_paisa_and_junk(rupees):
    with pytest.raises(ValueError):
        Money.from_rupees(rupees)


def test_to_rupees_is_exact():
    assert Money.to_rupees(452350) == Decimal("4523.5")
    assert Money.to_rupees(1) == Decimal("0.01")


def test_json_rupees_is_a_whole_number_when_it_can_be():
    assert Money.json_rupees(904700) == 9047 and isinstance(Money.json_rupees(904700), int)
    assert Money.json_rupees(452350) == 4523.5
    assert Money.json_rupees(5) == 0.05


@pytest.mark.parametrize(
    ("paise", "shown"),
    [
        (452350, "₹4,523.50"),
        (904700, "₹9,047"),
        (12345600, "₹1,23,456"),
        (1234567800, "₹1,23,45,678"),
        (99900, "₹999"),
        (100000, "₹1,000"),
        (5, "₹0.05"),
        (0, "₹0"),
    ],
)
def test_display_uses_indian_digit_grouping(paise, shown):
    assert Money.display(paise) == shown


@pytest.mark.parametrize("paise", [1, 99, 452350, 904700, 1234567899])
def test_round_trip(paise):
    assert Money.from_rupees(Money.to_rupees(paise)) == paise
    assert Money.from_rupees(Money.json_rupees(paise)) == paise
