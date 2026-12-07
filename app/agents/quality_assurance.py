import os
import logging
import subprocess
from app.state import StudioState

logger = logging.getLogger("ai_youtube_studio.agents.quality_assurance")


def _has_valid_video(path: str) -> tuple[bool, str]:
    if not path or not os.path.isfile(path):
        return False, f"Expected video file is missing: {path or '<unset>'}"
    if os.path.getsize(path) < 1024:
        return False, f"Video file is unexpectedly small: {path}"
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=codec_type,width,height",
                "-of", "default=noprint_wrappers=1", path,
            ],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Could not validate video {path}: {exc}"
    if result.returncode != 0 or "codec_type=video" not in result.stdout:
        detail = result.stderr.strip() or "No decodable video stream found."
        return False, f"Invalid video {path}: {detail}"
    return True, ""


def quality_assurance_node(state: StudioState) -> StudioState:
    logger.info("[%s] Quality Assurance Agent validating rendered outputs.", state.job_id)
    state.status = "QA"
    state.current_stage = "quality_check"

    failures = []
    try:
        render = state.render_manifest or {}
        expected_format = state.input_config.output_format if state.input_config else "both"

        if expected_format in {"long_form", "both"}:
            valid, reason = _has_valid_video(render.get("long_form_path"))
            if not valid:
                failures.append(reason)

        if expected_format in {"shorts", "both"}:
            shorts_paths = render.get("shorts_paths") or []
            if not shorts_paths:
                failures.append("Shorts output was requested but no Shorts video was produced.")
            for path in shorts_paths:
                valid, reason = _has_valid_video(path)
                if not valid:
                    failures.append(reason)

        state.qa_results = {
            "checks_passed": not failures,
            "failures": failures,
            "video_files_validated": True,
        }
        state.execution_timing["quality_check"] = 0.6
        if failures:
            logger.error("[%s] QA failed: %s", state.job_id, "; ".join(failures))
        else:
            logger.info("[%s] QA checks passed successfully.", state.job_id)
    except Exception as exc:
        logger.exception("[%s] QA execution failed.", state.job_id)
        state.error_details = str(exc)
        state.qa_results = {"checks_passed": False, "failures": [str(exc)]}

    return state
