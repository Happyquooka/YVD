#!/usr/bin/env python3
"""Retention cleanup for job workspaces and output packages.

Examples:
    python scripts/cleanup_jobs.py --dry-run
    python scripts/cleanup_jobs.py --days 3
    python scripts/cleanup_jobs.py --purge my-job-id
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.services.job_manager import JobManager  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Remove old job workspaces and outputs.")
    parser.add_argument("--days", type=int, default=None, help="Retention window in days")
    parser.add_argument("--dry-run", action="store_true", help="List without deleting")
    parser.add_argument("--purge", metavar="JOB_ID", help="Remove one specific job")
    parser.add_argument("--json", dest="json_output", action="store_true")
    args = parser.parse_args(argv)

    settings = Settings()
    settings.output_dir = (ROOT / settings.output_dir).resolve()
    settings.workspace_dir = (ROOT / settings.workspace_dir).resolve()
    manager = JobManager(settings)

    if args.purge:
        removed = manager.purge_job(
            manager.output_root, manager.workspace_root, args.purge
        )
    else:
        removed = manager.cleanup(retention_days=args.days, dry_run=args.dry_run)

    if args.json_output:
        print(
            json.dumps(
                {
                    "dry_run": bool(args.dry_run),
                    "purged": args.purge,
                    "removed": removed,
                },
                indent=2,
            )
        )
    else:
        action = "Would remove" if args.dry_run else "Removed"
        if not removed:
            print("Nothing to clean up.")
        for path in removed:
            print(f"{action}: {path}")
        print(f"\n{len(removed)} item(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
