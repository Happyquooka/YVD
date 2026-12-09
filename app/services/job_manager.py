"""Job identity, workspace lifecycle, locking, and retention."""

from __future__ import annotations

import logging
import os
import re
import secrets
import shutil
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterator

from app.config import Settings
from app.utils.files import ensure_dir, free_disk_mb, slugify
from app.utils.retry import ConfigurationError, DiskSpaceError, DuplicateJobError

logger = logging.getLogger(__name__)

_JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")


def new_job_id(topic: str) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{slugify(topic, 32)}-{secrets.token_hex(2)}"


def validate_job_id(job_id: str) -> str:
    if not _JOB_ID.match(job_id or ""):
        raise ConfigurationError(
            "JOB_ID must be 3-64 characters of letters, numbers, dash, or underscore"
        )
    return job_id


class JobManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.output_root = Path(settings.output_dir).resolve()
        self.workspace_root = Path(settings.workspace_dir).resolve()

    # ------------------------------------------------------------------
    def prepare(self, job_id: str | None, topic: str) -> tuple[str, Path, Path]:
        resolved = validate_job_id(job_id) if job_id else new_job_id(topic)
        workspace = self.workspace_root / resolved
        output = self.output_root / resolved
        ensure_dir(self.workspace_root)
        ensure_dir(self.output_root)
        ensure_dir(workspace)
        ensure_dir(output)
        free_mb = free_disk_mb(self.workspace_root)
        if free_mb < self.settings.min_free_disk_mb:
            raise DiskSpaceError(
                f"Only {free_mb} MB free in {self.workspace_root}; "
                f"MIN_FREE_DISK_MB={self.settings.min_free_disk_mb}"
            )
        logger.info("Prepared job %s (workspace=%s, output=%s)", resolved, workspace, output)
        return resolved, workspace, output

    # ------------------------------------------------------------------
    @contextmanager
    def lock(self, job_id: str) -> Iterator[Path]:
        """Prevent two workers from writing the same job workspace."""
        path = self.workspace_root / job_id / ".job.lock"
        ensure_dir(path.parent)
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            age_minutes = 0.0
            try:
                age_minutes = (
                    datetime.now(UTC)
                    - datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
                ).total_seconds() / 60
            except OSError:
                pass
            if age_minutes > self.settings.pipeline_timeout_minutes:
                logger.warning("Removing stale job lock %s (%.0f min old)", path, age_minutes)
                path.unlink(missing_ok=True)
                descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            else:
                raise DuplicateJobError(
                    f"Job {job_id} is already running or was not cleaned up "
                    f"(lock: {path}, age: {age_minutes:.0f} min)"
                ) from exc
        try:
            os.write(descriptor, f"pid={os.getpid()}\nstarted={datetime.now(UTC).isoformat()}\n".encode())
            os.close(descriptor)
            yield path
        finally:
            path.unlink(missing_ok=True)

    # ------------------------------------------------------------------
    def cleanup(self, *, retention_days: int | None = None, dry_run: bool = False) -> list[str]:
        days = retention_days if retention_days is not None else self.settings.artifact_retention_days
        cutoff = datetime.now(UTC) - timedelta(days=max(1, days))
        removed: list[str] = []
        for root in (self.workspace_root, self.output_root):
            if not root.exists():
                continue
            for entry in root.iterdir():
                if not entry.is_dir() and entry.suffix != ".zip":
                    continue
                try:
                    modified = datetime.fromtimestamp(entry.stat().st_mtime, tz=UTC)
                except OSError:
                    continue
                if modified >= cutoff:
                    continue
                removed.append(str(entry))
                if dry_run:
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
        logger.info(
            "Cleanup %s: %s item(s) older than %s days",
            "planned" if dry_run else "complete",
            len(removed),
            days,
        )
        return removed

    @staticmethod
    def purge_job(output_root: Path, workspace_root: Path, job_id: str) -> list[str]:
        """Remove one job's workspace, output directory, and ZIP."""
        removed: list[str] = []
        for candidate in (
            workspace_root / job_id,
            output_root / job_id,
            output_root / f"{job_id}.zip",
        ):
            if candidate.is_dir():
                shutil.rmtree(candidate, ignore_errors=True)
                removed.append(str(candidate))
            elif candidate.exists():
                candidate.unlink(missing_ok=True)
                removed.append(str(candidate))
        return removed
