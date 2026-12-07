import pytest
import os
from app.schemas import JobInputConfig
from app.state import StudioState
from app.graph.nodes import build_video_studio_graph

@pytest.mark.asyncio
async def test_end_to_end_pipeline():
    job_id = "test_e2e_job"
    input_config = JobInputConfig(
        topic="Introduction to Python",
        duration_minutes=2,
        content_style="educational",
        output_format="both",
        quality_preset="draft",
        job_id=job_id
    )
    
    initial_state = StudioState(
        job_id=job_id,
        input_config=input_config
    )
    
    graph = build_video_studio_graph()
    result = graph.invoke(initial_state)
    
    # LangGraph invoke may return a dict or StudioState depending on version
    status = result.get("status") if isinstance(result, dict) else result.status
    assert status == "COMPLETED"
    
    manifest_path = f"output/{job_id}/manifest.json"
    assert os.path.exists(manifest_path)
