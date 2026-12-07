import os
import pytest
from app.schemas import JobInputConfig,StudioState
from app.graph.nodes import build_video_studio_graph

@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("RUN_YVD_E2E") or not os.getenv("GEMINI_API_KEY"),reason="Set RUN_YVD_E2E=1 and GEMINI_API_KEY for the paid/network integration test.")
def test_end_to_end_pipeline():
    cfg=JobInputConfig(topic="How does backpropagation work?",duration_minutes=2,output_format="long_form",quality_preset="draft",job_id="e2e_test")
    result=build_video_studio_graph().invoke(StudioState(job_id="e2e_test",input_config=cfg))
    status=result.get("status") if isinstance(result,dict) else result.status
    qa=result.get("qa_results",{}) if isinstance(result,dict) else result.qa_results
    assert status=="COMPLETED" and qa.get("passed")
