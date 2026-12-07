import pytest
from app.config import get_settings
from app.schemas import JobInputConfig
from app.state import StudioState
from app.graph.workflow import route_after_qa

def test_settings_load():
    settings = get_settings()
    assert settings.gemini_model is not None
    assert settings.video_width == 1920

def test_job_input_schema():
    config = JobInputConfig(
        topic="Test Topic",
        duration_minutes=3,
        content_style="educational",
        output_format="both",
        job_id="test_123"
    )
    assert config.topic == "Test Topic"
    assert config.duration_minutes == 3
    assert config.job_id == "test_123"

def test_qa_routing():
    state = StudioState(job_id="test", qa_results={"checks_passed": True})
    assert route_after_qa(state) == "package_outputs"
    
    state_fail = StudioState(job_id="test", qa_results={"checks_passed": False})
    assert route_after_qa(state_fail) == "repair_or_retry"
