#!/usr/bin/env python3
"""Verify that this machine can run the studio.

Checks Python version, required packages, media binaries, configuration files,
and that the LangGraph workflow compiles. Exits non-zero if a fatal problem is
found so it can be used as a CI smoke step.

Usage:
    python scripts/validate_environment.py
    python scripts/validate_environment.py --json
"""

from __future__ import annotations

import argparse
import importlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[dict] = []


def record(name: str, ok: bool, detail: str, *, fatal: bool = True) -> None:
    RESULTS.append({"check": name, "ok": ok, "detail": detail, "fatal": fatal})


def check_python() -> None:
    version = sys.version_info
    ok = (version.major, version.minor) >= (3, 11)
    record("python", ok, f"{version.major}.{version.minor}.{version.micro} (need >= 3.11)")


def check_imports() -> None:
    required = [
        "langgraph",
        "pydantic",
        "pydantic_settings",
        "httpx",
        "PIL",
        "edge_tts",
    ]
    for name in required:
        try:
            module = importlib.import_module(name)
            record(f"import:{name}", True, getattr(module, "__version__", "installed"))
        except Exception as exc:  # noqa: BLE001 - reported
            record(f"import:{name}", False, f"{type(exc).__name__}: {exc}")
    for name in ("google.generativeai",):
        try:
            importlib.import_module(name)
            record(f"import:{name}", True, "installed (optional Gemini support)")
        except Exception as exc:  # noqa: BLE001
            record(f"import:{name}", False, f"optional, missing: {type(exc).__name__}", fatal=False)


def check_binaries() -> None:
    for name in ("ffmpeg", "ffprobe"):
        path = shutil.which(name)
        record(f"binary:{name}", bool(path), path or "not found (install ffmpeg)")
    manim = shutil.which("manim")
    record(
        "binary:manim",
        bool(manim),
        manim or "not found (optional; programmatic renderer is used)",
        fatal=False,
    )


def check_files() -> None:
    expected = [
        "config/themes/default.json",
        "config/rendering/presets.json",
        "config/prompts/research_synthesis.txt",
        "config/prompts/fact_check.txt",
        "config/prompts/script.txt",
        "config/prompts/storyboard.txt",
        "config/prompts/visual_plan.txt",
        ".github/workflows/generate-video.yml",
    ]
    for relative in expected:
        path = ROOT / relative
        record(f"file:{relative}", path.exists(), str(path))


def check_config() -> None:
    try:
        from app.config import Settings

        settings = Settings()
        settings.validate_runtime(require_media_tools=False)
        for name in ("output_dir", "workspace_dir"):
            setattr(settings, name, (ROOT / getattr(settings, name)).resolve())
        for name in ("theme_path", "rendering_presets_path", "prompts_dir"):
            setattr(settings, name, (ROOT / getattr(settings, name)).resolve())
        preset = settings.render_preset("standard")
        record(
            "config",
            True,
            f"llm={settings.effective_llm_provider} tts={settings.tts_provider} "
            f"search={settings.search_provider} preset={preset['name']}",
        )
    except Exception as exc:  # noqa: BLE001
        record("config", False, f"{type(exc).__name__}: {exc}")


def check_workflow_graph() -> None:
    try:
        from app.config import Settings
        from app.graph.nodes import PipelineNodes
        from app.graph.workflow import STAGES, build_workflow
        from app.providers.assets.factory import build_asset_provider
        from app.providers.llm.factory import build_llm
        from app.providers.search.factory import build_search_provider
        from app.providers.tts.factory import build_tts_provider

        settings = Settings()
        for name in ("output_dir", "workspace_dir", "theme_path", "rendering_presets_path", "prompts_dir"):
            setattr(settings, name, (ROOT / getattr(settings, name)).resolve())
        nodes = PipelineNodes(
            settings=settings,
            llm=build_llm(settings),
            search=build_search_provider(settings),
            tts=build_tts_provider(settings),
            assets=build_asset_provider(settings),
        )
        graph = build_workflow(settings, nodes)
        node_names = set(graph.get_graph().nodes.keys())
        missing = [stage for stage in STAGES if stage not in node_names]
        record(
            "workflow",
            not missing,
            f"{len(STAGES)} stages, {len(node_names)} nodes" + (f", missing={missing}" if missing else ""),
        )
    except Exception as exc:  # noqa: BLE001
        record("workflow", False, f"{type(exc).__name__}: {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", dest="json_output", action="store_true")
    args = parser.parse_args(argv)
    check_python()
    check_imports()
    check_binaries()
    check_files()
    check_config()
    check_workflow_graph()

    fatal_failures = [item for item in RESULTS if not item["ok"] and item["fatal"]]
    if args.json_output:
        print(json.dumps({"ok": not fatal_failures, "results": RESULTS}, indent=2))
    else:
        print(f"Environment check for {ROOT}\n")
        width = max(len(item["check"]) for item in RESULTS)
        for item in RESULTS:
            mark = "PASS" if item["ok"] else ("FAIL" if item["fatal"] else "WARN")
            print(f"  [{mark}] {item['check'].ljust(width)}  {item['detail']}")
        print("")
        if fatal_failures:
            print(f"{len(fatal_failures)} fatal problem(s) found.")
        else:
            print("All fatal checks passed.")
    return 1 if fatal_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
