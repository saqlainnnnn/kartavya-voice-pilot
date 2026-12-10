"""Typed provider failures (LLD §8.1, D45, D46). The run loop acts on the type, never on prose.

- `RateLimited`: slow down and retry; `retry_after` is the provider's hint in seconds, if any.
- `QuotaExhausted`: the daily free-tier quota is gone; the run pauses until tomorrow.
- `ProviderError`: anything else (bad request, server error, network failure, blocked reply).
"""


class ModelError(RuntimeError):
    """Base class: a model call failed."""


class RateLimited(ModelError):
    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class QuotaExhausted(ModelError):
    pass


class ProviderError(ModelError):
    def __init__(self, message: str, *, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status  # HTTP status, when there was a response
        self.code = code  # the provider's own error code, e.g. Groq's "json_validate_failed"


def parse_retry_after(value: str | None) -> float | None:
    """A `Retry-After` header in seconds. The HTTP-date form is not used by either provider."""
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


class ModelChanged(ModelError):
    """A provider answered with a model id other than the pinned one (D47)."""
