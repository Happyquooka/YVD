"""Small file-system helpers with path-traversal protection."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def sanitize_filename(name: str, default: str = "file") -> str:
    name = (name or "").strip().replace("\\", "/").split("/")[-1]
    name = _SAFE_NAME.sub("_", name).strip("._-")
    if not name:
        name = default
    return name[:120]


def slugify(value: str, max_length: int = 40) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return value[:max_length].strip("-") or "video"


def safe_join(base: Path, *parts: str) -> Path:
    """Join and resolve, refusing paths outside ``base``."""
    base_resolved = base.resolve()
    candidate = base_resolved.joinpath(*parts).resolve()
    if candidate != base_resolved and base_resolved not in candidate.parents:
        raise ValueError(f"Unsafe path escapes {base_resolved}: {candidate}")
    return candidate


def ensure_within(base: Path, candidate: Path) -> Path:
    base_resolved = base.resolve()
    resolved = candidate.resolve()
    if resolved != base_resolved and base_resolved not in resolved.parents:
        raise ValueError(f"Path {resolved} is outside allowed root {base_resolved}")
    return resolved


def atomic_write_json(path: Path, payload: Any) -> None:
    ensure_dir(path.parent)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    ensure_dir(path.parent)
    path.write_text(text, encoding="utf-8")


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def copy_file(source: Path, destination: Path) -> Path:
    ensure_dir(destination.parent)
    shutil.copy2(source, destination)
    return destination


def safe_rmtree(path: Path, allowed_root: Path) -> None:
    resolved = ensure_within(allowed_root, path)
    if resolved == allowed_root.resolve():
        raise ValueError("Refusing to delete the allowed root itself")
    if resolved.exists():
        shutil.rmtree(resolved)


_FONT_SEARCH_DIRS = (
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/dejavu",
    "/usr/share/fonts/truetype/liberation",
    "/usr/share/fonts/truetype/liberation2",
    "/usr/share/fonts/truetype/freefont",
    "/usr/share/fonts",
    "/Library/Fonts",
    "/System/Library/Fonts",
)


def find_font(filename: str) -> str | None:
    """Locate a font by filename, returning a path accepted by Pillow."""
    for directory in _FONT_SEARCH_DIRS:
        candidate = Path(directory) / filename
        if candidate.exists():
            return str(candidate)
    for directory in _FONT_SEARCH_DIRS:
        root = Path(directory)
        if not root.exists():
            continue
        for candidate in root.rglob(filename):
            if candidate.is_file():
                return str(candidate)
    return None


def free_disk_mb(path: Path) -> int:
    return shutil.disk_usage(path).free // (1024 * 1024)
