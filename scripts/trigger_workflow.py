#!/usr/bin/env python3
"""Dispatch the GitHub Actions video workflow from your machine.

This is a convenience wrapper around the same inputs the workflow accepts. It
never prints or transmits secrets beyond the Authorization header handled by the
client, and it can optionally poll for the run result.

Examples:
    python scripts/trigger_workflow.py --topic "How tides work" --duration 5
    python scripts/trigger_workflow.py --topic "Photosynthesis" --format shorts \
        --quality draft --wait
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.services.github_actions import GitHubActionsClient  # noqa: E402
from app.utils.retry import ConfigurationError, NetworkError  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trigger_workflow",
        description="Start the generate-video.yml workflow in GitHub Actions.",
    )
    parser.add_argument("--topic", required=True, help="Video topic (3-200 characters)")
    parser.add_argument("--duration", type=int, default=5, choices=[2, 3, 5, 8, 10, 12])
    parser.add_argument(
        "--style",
        default="educational",
        choices=["educational", "documentary", "cinematic", "technical", "explainer"],
    )
    parser.add_argument(
        "--format", dest="output_format", default="both", choices=["long_form", "shorts", "both"]
    )
    parser.add_argument("--language", default="en")
    parser.add_argument("--voice", default="en-US-AriaNeural")
    parser.add_argument("--quality", default="standard", choices=["draft", "standard", "ultra"])
    parser.add_argument("--job-id", default="", help="Optional deterministic job id")
    parser.add_argument("--ref", default=None, help="Git ref to run (default: GITHUB_REF)")
    parser.add_argument("--wait", action="store_true", help="Poll until the run finishes")
    parser.add_argument(
        "--poll-interval", type=float, default=15.0, help="Seconds between polls (default 15)"
    )
    parser.add_argument(
        "--timeout", type=float, default=1800.0, help="Max seconds to wait (default 1800)"
    )
    parser.add_argument("--json", dest="json_output", action="store_true")
    return parser


async def _wait_for_run(client: GitHubActionsClient, *, interval: float, timeout: float) -> dict:
    import time

    started = time.monotonic()
    last: dict = {}
    while time.monotonic() - started < timeout:
        last = await client.latest_run()
        status = last.get("status")
        if status == "completed":
            return last
        await asyncio.sleep(max(2.0, interval))
    last["timed_out"] = True
    return last


async def async_main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    # Environment variables take precedence; CLI flags override the obvious ones.
    settings.github_token = settings.github_token or os.getenv("GITHUB_TOKEN", "")
    inputs = {
        "topic": args.topic,
        "duration_minutes": args.duration,
        "content_style": args.style,
        "output_format": args.output_format,
        "language": args.language,
        "narration_voice": args.voice,
        "quality_preset": args.quality,
        "job_id": args.job_id,
    }
    client = GitHubActionsClient(settings)
    try:
        dispatch = await client.dispatch(inputs, ref=args.ref)
        payload: dict = {"dispatch": dispatch}
        if args.wait:
            payload["run"] = await _wait_for_run(
                client, interval=args.poll_interval, timeout=args.timeout
            )
        if args.json_output:
            print(json.dumps(payload, indent=2))
        else:
            print("Workflow dispatched.")
            print(f"  Repository: {dispatch['repository']}")
            print(f"  Workflow:   {dispatch['workflow']} @ {dispatch['ref']}")
            print(f"  Runs:       {dispatch['run_url']}")
            for key, value in dispatch["inputs"].items():
                print(f"  {key}: {value}")
            run = payload.get("run")
            if run:
                print(f"  Run status: {run.get('status')} / {run.get('conclusion')}")
                if run.get("url"):
                    print(f"  Run URL:    {run['url']}")
        return 0
    except (ConfigurationError, NetworkError) as exc:
        print(f"Could not dispatch workflow: {exc}", file=sys.stderr)
        return 2
    finally:
        await client.close()


def main() -> None:
    raise SystemExit(asyncio.run(async_main()))


if __name__ == "__main__":
    main()
