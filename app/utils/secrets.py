"""Secret redaction for logs, reports, and error messages."""

from __future__ import annotations

import re

_SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[=:]\s*([^\s,;'\"]+)"),
    re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._\-]{12,})"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),  # Google API keys
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),  # GitHub tokens
)


def redact_text(value: str) -> str:
    if not value:
        return value
    text = str(value)
    text = _SECRET_PATTERNS[0].sub(lambda m: f"{m.group(1)}=***", text)
    text = _SECRET_PATTERNS[1].sub(lambda m: f"{m.group(1)}***", text)
    text = _SECRET_PATTERNS[2].sub("***", text)
    text = _SECRET_PATTERNS[3].sub("***", text)
    return text


def redact_mapping(data: dict) -> dict:
    secret_markers = ("key", "token", "secret", "password")
    clean: dict = {}
    for key, value in data.items():
        if any(marker in str(key).lower() for marker in secret_markers):
            clean[key] = "***" if value else ""
        elif isinstance(value, dict):
            clean[key] = redact_mapping(value)
        else:
            clean[key] = value
    return clean
