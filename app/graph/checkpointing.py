"""Checkpoint backend selection.

Memory is the safe default. SQLite is optional and degrades to memory when the
optional dependency is unavailable, so the pipeline never fails to start just
because a checkpoint backend is missing.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from app.config import Settings

logger = logging.getLogger(__name__)


def build_checkpointer(settings: Settings) -> Any:
    if settings.checkpoint_backend == "sqlite":
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver  # type: ignore

            path = Path(settings.workspace_dir) / "checkpoints.sqlite"
            path.parent.mkdir(parents=True, exist_ok=True)
            import sqlite3

            connection = sqlite3.connect(str(path), check_same_thread=False)
            logger.info("Using SQLite checkpoints at %s", path)
            return SqliteSaver(connection)
        except Exception as exc:  # pragma: no cover - optional dependency
            logger.warning(
                "SQLite checkpoint backend unavailable (%s); using in-memory checkpoints",
                exc,
            )
    from langgraph.checkpoint.memory import MemorySaver

    return MemorySaver()


def thread_config(job_id: str) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": job_id},
        "recursion_limit": 60,
    }
