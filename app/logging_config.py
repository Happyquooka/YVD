"""Structured logging with job/stage context and secret redaction."""

from __future__ import annotations

import json
import logging
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from app.utils.secrets import redact_text

_job_id: ContextVar[str] = ContextVar("job_id", default="")
_stage: ContextVar[str] = ContextVar("stage", default="")

_STANDARD_ATTRS = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "taskName", "message",
}


class SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact_text(record.getMessage())
            record.args = ()
        except Exception:  # pragma: no cover - never break logging
            pass
        if record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
            "job_id": _job_id.get() or getattr(record, "job_id", ""),
            "stage": _stage.get() or getattr(record, "stage", ""),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                if key in {"event", "data", "duration_seconds", "retry"}:
                    payload[key] = value
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


class HumanFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        job = _job_id.get() or "-"
        stage = _stage.get() or "-"
        base = (
            f"{datetime.fromtimestamp(record.created, UTC).strftime('%H:%M:%S')} "
            f"{record.levelname:<7} [{job}/{stage}] {record.name}: "
            f"{redact_text(record.getMessage())}"
        )
        event = getattr(record, "event", "")
        if event:
            base += f" event={event}"
        if record.exc_info:
            base += "\n" + redact_text(self.formatException(record.exc_info))
        return base


def configure_logging(
    *,
    level: str = "INFO",
    json_logs: bool = True,
    log_file: Path | None = None,
    job_id: str = "",
) -> None:
    _job_id.set(job_id)
    root = logging.getLogger()
    root.setLevel(level.upper())
    for handler in list(root.handlers):
        if getattr(handler, "_studio_handler", False):
            root.removeHandler(handler)
    formatter: logging.Formatter = JsonFormatter() if json_logs else HumanFormatter()
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    stream.addFilter(SecretRedactionFilter())
    stream._studio_handler = True  # type: ignore[attr-defined]
    root.addHandler(stream)
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler.addFilter(SecretRedactionFilter())
        file_handler._studio_handler = True  # type: ignore[attr-defined]
        root.addHandler(file_handler)
    # Keep noisy third-party loggers useful but not overwhelming.
    for noisy in ("httpx", "httpcore", "urllib3", "google", "manim"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def bind_job(job_id: str) -> None:
    _job_id.set(job_id)


@contextmanager
def stage_context(stage: str) -> Iterator[None]:
    token = _stage.set(stage)
    try:
        yield
    finally:
        _stage.reset(token)


def log_event(logger: logging.Logger, event: str, **data: Any) -> None:
    logger.info("event=%s", event, extra={"event": event, "data": data})
