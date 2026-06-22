"""Structured logging configuration.

Stage 0 logs to console. Later stages should also add JSONL audit logs per run.

The package declares ``structlog`` as a dependency. This module also has a
small stdlib fallback so tests can still run in constrained environments before
the editable install is performed.
"""

from __future__ import annotations

import logging
import sys


def configure_logging(level: str = "INFO", json_logs: bool = False) -> None:
    """Configure logging.

    Prefer structlog when available; fall back to stdlib logging if the package
    has not yet been installed with its dependencies.
    """

    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
        level=numeric_level,
        force=True,
    )

    try:
        import structlog  # type: ignore
    except ModuleNotFoundError:
        logging.getLogger(__name__).debug(
            "structlog not installed; using stdlib logging fallback"
        )
        return

    timestamper = structlog.processors.TimeStamper(fmt="iso")
    processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if json_logs:
        processors.append(structlog.processors.JSONRenderer())
    else:
        processors.append(structlog.dev.ConsoleRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
