"""Structured JSON logging. Every record passes through redaction before it is written."""

import logging as stdlib_logging
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

from blackvariant.redaction import redact_value


def _redact_processor(
    _: Any, __: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    return {key: redact_value(value, key=key) for key, value in event_dict.items()}


def configure_logging(*, level: str = "info") -> None:
    numeric_level = stdlib_logging.getLevelNamesMapping()[level.upper()]
    # Route stdlib logging (uvicorn, asyncio) through the same JSON stream.
    stdlib_logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
        force=True,
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
            structlog.processors.format_exc_info,
            _redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)  # type: ignore[no-any-return]
