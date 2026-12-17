"""Structured JSON logging with structlog.

Both structlog loggers and standard-library loggers (uvicorn, sqlalchemy, ...)
are rendered as one JSON object per line on stdout.
"""

import json
import logging
import re
import sys

import structlog
from structlog.typing import Processor


def _json_dumps(obj: object, **kwargs: object) -> str:
    # The standard library, not orjson: orjson 3.13 (the latest) has open heap-overflow
    # advisories, and log lines carry text from callers.
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), **kwargs)  # type: ignore[arg-type]


# Query parameters that carry secrets (the Exotel webhook token is in the URL Exotel calls).
_SECRET_QUERY = re.compile(r"((?:^|[?&])(?:token|secret|key|password|code)=)[^&\s\"]*", re.I)


def redact(text: str) -> str:
    """'...?token=abc&x=1' -> '...?token=[hidden]&x=1'."""
    return _SECRET_QUERY.sub(r"\1[hidden]", text)


class _RedactAccessLog(logging.Filter):
    """Uvicorn logs every request line with its query string: hide the secrets in it."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        return True


def setup_logging(level: str = "INFO") -> None:
    """Configure structlog and route standard-library logging through it."""
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(serializer=_json_dumps),
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())

    # Let uvicorn's loggers propagate to the root JSON handler.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _RedactAccessLog) for f in access.filters):
        access.addFilter(_RedactAccessLog())


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger."""
    return structlog.stdlib.get_logger(name)
