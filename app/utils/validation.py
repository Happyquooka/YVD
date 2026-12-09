"""Input and path validation shared by the API trigger and the pipeline."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

from app.utils.files import safe_join

JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
LANGUAGE_PATTERN = re.compile(r"^[a-z]{2}(-[A-Za-z]{2,4})?$")


def sanitize_text(value: str, *, max_length: int = 500, allow_newlines: bool = False) -> str:
    if value is None:
        return ""
    value = unicodedata.normalize("NFKC", str(value))
    if not allow_newlines:
        value = value.replace("\r", " ").replace("\n", " ")
    cleaned = "".join(ch for ch in value if ch == "\n" or ch == "\t" or ord(ch) >= 32)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned[:max_length]


def validate_job_id(value: str) -> str:
    value = (value or "").strip()
    if not JOB_ID_PATTERN.match(value):
        raise ValueError(
            "job_id must be 3-64 characters, start with a letter/digit, and "
            "contain only letters, digits, hyphens, and underscores"
        )
    return value


def validate_http_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Invalid HTTP(S) URL: {value!r}")
    if parsed.username or parsed.password:
        raise ValueError("URLs with embedded credentials are not allowed")
    return value


def validate_language(value: str) -> str:
    if not LANGUAGE_PATTERN.match(value):
        raise ValueError("language must look like 'en' or 'en-US'")
    return value


def ensure_workspace_path(root: Path, *parts: str) -> Path:
    return safe_join(root, *parts)


def safe_relative_path(path: Path, root: Path) -> str:
    resolved = path.resolve()
    root_resolved = root.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ValueError(f"{path} is outside {root}")
    return str(resolved.relative_to(root_resolved)).replace("\\", "/")
