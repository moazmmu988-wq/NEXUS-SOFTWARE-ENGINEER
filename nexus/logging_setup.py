"""Logging setup: console plus a rotating file under the data directory."""
from __future__ import annotations

import logging
import time
import logging.handlers
import sys
from pathlib import Path

from . import config

_CONFIGURED = False
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup(level: str | None = None, log_file: str | Path | None = None) -> logging.Logger:
    """Configure root logging once and return the package logger."""
    global _CONFIGURED
    logger = logging.getLogger("nexus")
    if _CONFIGURED:
        return logger
    lvl = (level or config.get("app", "log_level", "INFO") or "INFO").upper()
    logger.setLevel(getattr(logging, lvl, logging.INFO))
    fmt = logging.Formatter(FORMAT)

    stream = logging.StreamHandler(stream=sys.stderr)
    stream.setFormatter(fmt)
    logger.addHandler(stream)

    target = Path(log_file) if log_file else config.path_for("logs", "nexus.log")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(target, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except OSError:
        logger.warning("could not open log file %s; console logging only", target)

    logger.propagate = False
    _CONFIGURED = True
    return logger


def get_logger(name: str) -> logging.Logger:
    setup()
    return logging.getLogger(f"nexus.{name}")


_ERRORS: list = []
_MAX_ERRORS = 100


class _RingHandler(logging.Handler):
    """Keep the last errors in memory so the dashboard can show them."""

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.WARNING:
            return
        try:
            _ERRORS.append({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                            "level": record.levelname,
                            "logger": record.name,
                            "message": record.getMessage()[:500]})
            del _ERRORS[:-_MAX_ERRORS]
        except Exception:
            pass


def recent_errors(limit: int = 30) -> list:
    return list(reversed(_ERRORS))[:limit]


def _install_ring() -> None:
    root = logging.getLogger("nexus")
    if not any(isinstance(handler, _RingHandler) for handler in root.handlers):
        root.addHandler(_RingHandler())


_install_ring()
