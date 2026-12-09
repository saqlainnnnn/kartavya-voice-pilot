from typing import TextIO

import structlog

from loan_system.redaction import redact


def _redact_event(_logger, _method, event_dict):
    return redact(event_dict)


def configure_logging(stream: TextIO | None = None) -> None:
    """JSON logs to `stream` (stdout by default), redacted as the last step before rendering."""
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact_event,
            structlog.processors.JSONRenderer(default=str),
        ],
        logger_factory=structlog.PrintLoggerFactory(stream),
        cache_logger_on_first_use=False,
    )
