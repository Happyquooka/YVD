"""Artifact collection, checksums, and reproducible ZIP packaging."""

from __future__ import annotations

import hashlib
import logging
import shutil
import zipfile
from pathlib import Path
from typing import Iterable

from app.utils.files import ensure_dir
from app.utils.retry import StudioError

logger = logging.getLogger(__name__)

_SKIP_SUFFIXES = {".tmp", ".part", ".lock"}
_SKIP_NAMES = {".DS_Store", "Thumbs.db"}


class PackagingError(StudioError):
    category = "packaging"


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def iter_files(root: Path) -> Iterable[Path]:
    if not root.exists():
        return []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name in _SKIP_NAMES or path.suffix.lower() in _SKIP_SUFFIXES:
            continue
        if path.name.endswith(".zip"):
            continue
        yield path


def copy_into(source: Path, destination: Path) -> Path:
    if not source.exists():
        raise PackagingError(f"Cannot package missing file: {source}")
    ensure_dir(destination.parent)
    shutil.copy2(source, destination)
    return destination


def write_checksums(root: Path, output: Path) -> Path:
    lines = []
    for path in iter_files(root):
        if path == output:
            continue
        relative = path.relative_to(root).as_posix()
        lines.append(f"{sha256_file(path)}  {relative}")
    ensure_dir(output.parent)
    output.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return output


def zip_directory(source_dir: Path, zip_path: Path, *, arc_root: str | None = None) -> Path:
    if not source_dir.exists():
        raise PackagingError(f"Package directory does not exist: {source_dir}")
    ensure_dir(zip_path.parent)
    temp = zip_path.with_suffix(zip_path.suffix + ".part")
    temp.unlink(missing_ok=True)
    prefix = arc_root if arc_root is not None else source_dir.name
    count = 0
    try:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in iter_files(source_dir):
                relative = path.relative_to(source_dir).as_posix()
                archive.write(path, f"{prefix}/{relative}" if prefix else relative)
                count += 1
        temp.replace(zip_path)
    except (OSError, zipfile.BadZipFile) as exc:
        temp.unlink(missing_ok=True)
        raise PackagingError(f"Could not create ZIP archive {zip_path}: {exc}") from exc
    logger.info("Wrote %s files to %s", count, zip_path)
    return zip_path


def safe_clean(directory: Path, root: Path) -> None:
    """Remove a directory only when it is a strict descendant of ``root``."""
    try:
        resolved = directory.resolve()
        root_resolved = root.resolve()
    except OSError as exc:
        raise PackagingError(f"Could not resolve path {directory}: {exc}") from exc
    if resolved == root_resolved or root_resolved not in resolved.parents:
        raise PackagingError(f"Refusing to remove unsafe path: {directory}")
    if resolved.exists():
        shutil.rmtree(resolved, ignore_errors=False)
