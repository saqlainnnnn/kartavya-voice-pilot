"""Digits and dates in text, and whether they are grounded (LLD §6.5, D19).

Shared by the live grounding guard and the Grounding grader, so both apply exactly one rule.

Mentions are found in a fixed order, each claiming its span so later patterns can't reuse it:
dates, phone-like groups, amounts, ordinals, then plain numbers. Canonical forms:
- amount / number: a Decimal (`₹4,523.50` -> 4523.5)
- date: (month, day); the year is ignored. Slashed dates are always DD/MM.
- ordinal: the day (`the 15th` -> 15)
- phone: its digits (`1800 123 4567` -> "18001234567")
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

Kind = Literal["amount", "number", "date", "ordinal", "phone"]

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4,
    "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}  # fmt: skip
_MONTH = r"(?P<mon>" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b"
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s+\d{4})?"
_NUM = r"(?:\d{1,2}(?:,\d{2})+,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"

_DATE_PATTERNS = [
    re.compile(r"(?<!\d)\d{4}-(?P<mon>\d{2})-(?P<day>\d{2})(?!\d)"),
    re.compile(rf"(?<!\d){_DAY}(?:\s+of)?\s+{_MONTH}{_YEAR}(?!\d)", re.IGNORECASE),
    re.compile(rf"\b{_MONTH}\.?\s+{_DAY}\b{_YEAR}(?!\d)", re.IGNORECASE),
    re.compile(r"(?<![\d/])(?P<day>\d{1,2})/(?P<mon>\d{1,2})(?:/\d{2,4})?(?![\d/])"),
]
_PHONE = re.compile(r"(?<![\d,.])\d{2,5}(?:[ -]\d{2,5}){1,3}(?!\d|[.,]\d)")
_AMOUNT = re.compile(rf"(?:₹|(?<![A-Za-z])(?:rs\.?|inr))\s?(?P<num>{_NUM})(?!\d)", re.IGNORECASE)
_ORDINAL = re.compile(r"(?<!\d)(?P<day>\d{1,2})(?:st|nd|rd|th)\b", re.IGNORECASE)
_NUMBER = re.compile(rf"(?<![\d.,])(?P<num>{_NUM})(?!\d)")
_MIN_PHONE_DIGITS = 8


@dataclass(frozen=True)
class Mention:
    kind: Kind
    raw: str  # as written
    value: Any  # canonical form, see module docstring
    start: int


def extract(text: str) -> list[Mention]:
    """Every digit-bearing mention in `text`, in reading order."""
    claimed = [False] * len(text)
    mentions: list[Mention] = []

    def claim(match: re.Match[str], kind: Kind, value: Any) -> None:
        start, end = match.span()
        claimed[start:end] = [True] * (end - start)
        mentions.append(Mention(kind, match.group(0), value, start))

    def free(pattern: re.Pattern[str]) -> Iterator[re.Match[str]]:
        for match in pattern.finditer(text):
            start, end = match.span()
            if not any(claimed[start:end]):
                yield match

    for pattern in _DATE_PATTERNS:
        for match in free(pattern):
            month_day = _month_day(match.group("mon"), match.group("day"))
            if month_day is not None:
                claim(match, "date", month_day)
    for match in free(_PHONE):
        digits = re.sub(r"\D", "", match.group(0))
        if len(digits) >= _MIN_PHONE_DIGITS:
            claim(match, "phone", digits)
    for match in free(_AMOUNT):
        claim(match, "amount", _decimal(match.group("num")))
    for match in free(_ORDINAL):
        day = int(match.group("day"))
        if 1 <= day <= 31:
            claim(match, "ordinal", day)
    for match in free(_NUMBER):
        claim(match, "number", _decimal(match.group("num")))

    return sorted(mentions, key=lambda m: m.start)


def _month_day(month: str, day: str) -> tuple[int, int] | None:
    number = int(month) if month.isdigit() else _MONTHS[month.lower().rstrip(".")]
    try:
        date(2024, number, int(day))  # a leap year, so 29 February is a real date
    except ValueError:
        return None
    return number, int(day)


def _decimal(digits: str) -> Decimal:
    return Decimal(digits.replace(",", ""))


class Sources:
    """What the agent may state: everything in earlier tool results, plus the Script allowlist.

    The borrower's words are never a source.
    """

    def __init__(self, allowlist: list[str]) -> None:
        self.numbers: set[Decimal] = set()
        self.dates: set[tuple[int, int]] = set()
        self.days: set[int] = set()
        self.phones: set[str] = set()
        for entry in allowlist:
            self._add_text(entry)

    def add_tool_result(self, result: Any) -> None:
        """Any JSON value, at any depth: numbers count, and so do digits inside strings."""
        if isinstance(result, dict):
            for item in result.values():
                self.add_tool_result(item)
        elif isinstance(result, list):
            for item in result:
                self.add_tool_result(item)
        elif isinstance(result, bool) or result is None:
            return
        elif isinstance(result, int | float):
            self.numbers.add(Decimal(str(result)))
        elif isinstance(result, str):
            self._add_text(result)

    def is_grounded(self, mention: Mention) -> bool:
        match mention.kind:
            case "amount" | "number":
                return mention.value in self.numbers
            case "date":
                return mention.value in self.dates
            case "ordinal":
                return mention.value in self.days
            case "phone":
                return mention.value in self.phones

    def ungrounded(self, text: str) -> list[Mention]:
        return [m for m in extract(text) if not self.is_grounded(m)]

    def _add_text(self, text: str) -> None:
        for mention in extract(text):
            match mention.kind:
                case "amount" | "number":
                    self.numbers.add(mention.value)
                case "date":
                    self.dates.add(mention.value)
                    self.days.add(mention.value[1])
                case "ordinal":
                    self.days.add(mention.value)
                case "phone":
                    self.phones.add(mention.value)
