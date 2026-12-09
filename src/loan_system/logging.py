import structlog

from loan_system.redaction import redact


def _redact_event(_logger, _method, event_dict):
    return redact(event_dict)


def configure_logging() -> None:
    """JSON logs to stdout, with redaction as the last step before rendering."""
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact_event,
            structlog.processors.JSONRenderer(default=str),
        ],
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )
