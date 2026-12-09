"""Redaction of personal data before it is logged or audited (LLD §5.7).

This is the field-name layer, for structured data. The free-text pattern layer arrives with
the tools that take free text (ticket 06).
"""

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


def redact(value: Any) -> Any:
    """Return a copy of `value` with every redacted field's value replaced, at any depth."""
    if isinstance(value, Mapping):
        return {
            key: f"[REDACTED:{key}]"
            if key in REDACTED_FIELDS and item is not None
            else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact(item) for item in value]
    return value
