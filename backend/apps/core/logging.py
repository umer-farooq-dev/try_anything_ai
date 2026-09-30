"""structlog JSON logging with PII redaction (ADR-020, docs/09 §2, docs/11 §6)."""

import hashlib

import structlog
from structlog.typing import Processor

_SECRET_WORDS = ("password", "token", "secret", "authorization", "cookie")


def redact_processor(_logger, _method, event_dict):
    """Secrets → [REDACTED]; emails → short sha256 so events stay correlatable without the address."""
    for key, value in list(event_dict.items()):
        lowered = key.lower()
        if "email" in lowered and isinstance(value, str):
            event_dict[key] = "sha256:" + hashlib.sha256(value.strip().lower().encode()).hexdigest()[:16]
        elif any(word in lowered for word in _SECRET_WORDS):
            event_dict[key] = "[REDACTED]"
    return event_dict


SHARED_PROCESSORS: list[Processor] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.processors.TimeStamper(fmt="iso", utc=True, key="ts"),
    redact_processor,
]


def configure(level: str = "INFO") -> dict:
    """Configure structlog and return the matching Django LOGGING dict (stdlib logs are JSON too)."""
    structlog.configure(
        processors=[*SHARED_PROCESSORS, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "json": {
                "()": structlog.stdlib.ProcessorFormatter,
                "processors": [
                    structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                    structlog.processors.EventRenamer("msg"),
                    structlog.processors.format_exc_info,
                    structlog.processors.JSONRenderer(),
                ],
                "foreign_pre_chain": SHARED_PROCESSORS,
            }
        },
        "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
        "root": {"handlers": ["console"], "level": level},
        "loggers": {"django.server": {"level": "WARNING"}},
    }
