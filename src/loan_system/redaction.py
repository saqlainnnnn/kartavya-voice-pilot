"""Redaction of personal data before it is logged or audited (LLD §5.7).

Two layers:
1. By field name, for structured data: the whole value is replaced.
2. By pattern, for free text: personal-looking substrings are replaced. It applies to free-text
   fields, and to every string when the data's shape can't be trusted (an invalid request body).
"""

import re
from collections.abc import Mapping
from typing import Any

REDACTED_FIELDS = frozenset(
    {
        "first_name",
        "last_name",
        "dob",
        "mobile",
        "mobile_last4",
        "utr",
        "account_number",
        "call_token",
    }
)
FREE_TEXT_FIELDS = frozenset({"note", "message"})

# Order matters: the more specific shapes go first.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pan", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("utr", re.compile(r"\b[A-Z]{4}\d{8,}\b")),
    ("date", re.compile(r"\b\d{4}-\d{2}-\d{2}\b")),
    ("date", re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")),
    ("mobile", re.compile(r"\b[6-9]\d{9}\b")),
    ("number", re.compile(r"\b\d{9,18}\b")),  # account numbers, 12-digit UTRs
)


def redact_text(text: str) -> str:
    for kind, pattern in PATTERNS:
        text = pattern.sub(f"[REDACTED:{kind}]", text)
    return text


def redact(value: Any, *, untrusted: bool = False) -> Any:
    """A copy of `value` with personal data replaced, at any depth.

    `untrusted=True` runs the pattern layer over every string, not only free-text fields.
    """
    if isinstance(value, Mapping):
        return {key: _redact_item(key, item, untrusted) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [redact(item, untrusted=untrusted) for item in value]
    if isinstance(value, str) and untrusted:
        return redact_text(value)
    return value


def _redact_item(key: Any, item: Any, untrusted: bool) -> Any:
    if item is None:
        return None
    if key in REDACTED_FIELDS:
        return f"[REDACTED:{key}]"
    if key in FREE_TEXT_FIELDS and isinstance(item, str):
        return redact_text(item)
    return redact(item, untrusted=untrusted)
