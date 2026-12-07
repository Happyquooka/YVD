import ast
from pathlib import Path
from app.schemas import JobInputConfig,StudioState
from app.graph.nodes import build_video_studio_graph

def test_job_config_and_state():
    cfg=JobInputConfig(topic="Test",job_id="unit_test")
    state=StudioState(job_id="unit_test",input_config=cfg)
    assert state.status=="QUEUED"
    assert cfg.output_format=="both"

def test_langgraph_compiles():
    assert build_video_studio_graph() is not None

def test_manim_scene_is_valid_python():
    ast.parse(Path("app/render/manim_scene.py").read_text(encoding="utf-8"))
