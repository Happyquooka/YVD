import os
import uuid
import argparse
import sys
from app.config import get_settings
from app.logging_config import setup_logging
from app.schemas import JobInputConfig
from app.state import StudioState
from app.graph.nodes import build_video_studio_graph

def main():
    parser = argparse.ArgumentParser(description="AI YouTube Video Studio Execution CLI")
    parser.add_argument("--topic", type=str, default="The Architecture of Agentic AI Systems", help="Video topic")
    parser.add_argument("--duration", type=int, default=5, help="Video duration in minutes")
    parser.add_argument("--style", type=str, default="educational", help="Content style")
    parser.add_argument("--format", type=str, default="both", help="Output format: long_form, shorts, both")
    parser.add_argument("--quality", type=str, default="ultra", help="Quality preset: draft, standard, ultra")
    parser.add_argument("--voice", type=str, default="en-US-AriaNeural", help="Narration voice")
    parser.add_argument("--job-id", type=str, default="", help="Optional Job ID")
    
    args = parser.parse_args()
    
    settings = get_settings()
    logger = setup_logging(settings.log_level)
    
    job_id = args.job_id or f"job_{uuid.uuid4().hex[:8]}"
    logger.info(f"Starting AI YouTube Video Studio CLI. Job ID: {job_id}")
    
    input_config = JobInputConfig(
        topic=args.topic,
        duration_minutes=args.duration,
        content_style=args.style,
        output_format=args.format,
        language="en",
        narration_voice=args.voice,
        quality_preset=args.quality,
        job_id=job_id
    )
    
    initial_state = StudioState(
        job_id=job_id,
        input_config=input_config
    )
    
    graph = build_video_studio_graph()
    
    try:
        final_state = graph.invoke(initial_state)
        logger.info(f"Job {job_id} completed successfully! Status: {final_state.get('status', 'COMPLETED')}")
        logger.info(f"Outputs stored in output/{job_id}/")
    except Exception as e:
        logger.error(f"Job {job_id} failed with error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
