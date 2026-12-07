import argparse
import re
import sys
import uuid

from app.config import get_settings
from app.logging_config import setup_logging
from app.schemas import JobInputConfig
from app.state import StudioState
from app.graph.nodes import build_video_studio_graph


def main() -> None:
    parser = argparse.ArgumentParser(description="AI YouTube Video Studio")
    parser.add_argument("--topic", required=True, help="Video topic")
    parser.add_argument("--duration", type=int, default=5, help="Target duration in minutes")
    parser.add_argument("--style", default="educational")
    parser.add_argument("--format", dest="output_format", default="both")
    parser.add_argument("--language", default="en")
    parser.add_argument("--quality", default="ultra")
    parser.add_argument("--voice", default="en-US-AriaNeural")
    parser.add_argument("--job-id", default="")
    args = parser.parse_args()

    settings = get_settings()
    logger = setup_logging(settings.log_level)
    if not settings.gemini_api_key or not settings.gemini_api_key.strip():
        logger.error("GEMINI_API_KEY is missing. Configure it as a GitHub Actions secret.")
        sys.exit(2)

    if args.duration < 1 or args.duration > 60:
        parser.error("--duration must be between 1 and 60 minutes")
    if args.output_format not in {"long_form", "shorts", "both"}:
        parser.error("--format must be long_form, shorts, or both")
    if args.quality not in {"draft", "standard", "ultra"}:
        parser.error("--quality must be draft, standard, or ultra")

    job_id = args.job_id or f"job_{uuid.uuid4().hex[:10]}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", job_id):
        parser.error("--job-id must be 1-64 safe characters (letters, digits, _, ., -)")

    logger.info("Starting YouTube Video Studio. Job ID: %s", job_id)
    input_config = JobInputConfig(
        topic=args.topic,
        duration_minutes=args.duration,
        content_style=args.style,
        output_format=args.output_format,
        language=args.language,
        narration_voice=args.voice,
        quality_preset=args.quality,
        job_id=job_id,
    )
    initial_state = StudioState(job_id=job_id, input_config=input_config)

    try:
        graph = build_video_studio_graph()
        final_state = graph.invoke(initial_state)
        status = getattr(final_state, "status", None)
        if isinstance(final_state, dict):
            status = final_state.get("status", status)
        if status not in {"COMPLETED", "SUCCESS"}:
            raise RuntimeError(f"Pipeline ended without success (status={status!r}).")
        qa_results = getattr(final_state, "qa_results", None)
        if isinstance(final_state, dict):
            qa_results = final_state.get("qa_results", qa_results)
        if not qa_results or not qa_results.get("checks_passed", False):
            failures = (qa_results or {}).get("failures", [])
            raise RuntimeError(f"Video QA failed; refusing to report success. Details: {failures}")
        logger.info("Job %s completed. Output: output/%s/", job_id, job_id)
    except Exception:
        logger.exception("Job %s failed.", job_id)
        sys.exit(1)


if __name__ == "__main__":
    main()
