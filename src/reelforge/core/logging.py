"""Structured logging (structlog) with a JSON renderer for machine parsing and a
pretty console renderer for humans.

Every log carries {tenant_id, job_id, step, agent, provider} when available so the
A2A hop chain is traceable end-to-end (see docs/components/subsystems/observability.md).
"""

from __future__ import annotations

import logging
import sys

import structlog


def configure_logging(json_logs: bool = False, level: str = "INFO") -> None:
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stderr,
        level=getattr(logging, level.upper(), logging.INFO),
    )

    processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    processors.append(
        structlog.processors.JSONRenderer() if json_logs else structlog.dev.ConsoleRenderer(colors=True)
    )
    structlog.configure(processors=processors, wrapper_class=structlog.make_filtering_bound_logger(
        getattr(logging, level.upper(), logging.INFO)
    ))


def get_logger(name: str = "reelforge") -> structlog.BoundLogger:
    return structlog.get_logger(name)


def bind_job(**kwargs) -> None:
    """Bind job/tenant/step context to all subsequent log lines in this task."""
    structlog.contextvars.bind_contextvars(**{k: v for k, v in kwargs.items() if v is not None})
