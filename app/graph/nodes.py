from langgraph.graph import StateGraph, END
from app.state import StudioState
from app.graph.workflow import (
    initialize_job_node,
    validate_input_node,
    repair_or_retry_node,
    finalize_job_node,
    route_after_qa
)
from app.agents.research import research_node
from app.agents.fact_checker import fact_checker_node
from app.agents.script_writer import script_writer_node
from app.agents.storyboard import storyboard_node
from app.agents.visual_planner import visual_planner_node
from app.agents.asset_discovery import asset_discovery_node
from app.agents.narration import narration_node
from app.agents.renderer import renderer_node
from app.agents.quality_assurance import quality_assurance_node
from app.agents.packaging import packaging_node

def build_video_studio_graph():
    workflow = StateGraph(StudioState)

    # Add nodes
    workflow.add_node("initialize_job", initialize_job_node)
    workflow.add_node("validate_input", validate_input_node)
    workflow.add_node("research", research_node)
    workflow.add_node("verify_facts", fact_checker_node)
    workflow.add_node("write_script", script_writer_node)
    workflow.add_node("create_storyboard", storyboard_node)
    workflow.add_node("plan_visuals", visual_planner_node)
    workflow.add_node("discover_assets", asset_discovery_node)
    workflow.add_node("generate_narration", narration_node)
    workflow.add_node("render_video", renderer_node)
    workflow.add_node("quality_check", quality_assurance_node)
    workflow.add_node("repair_or_retry", repair_or_retry_node)
    workflow.add_node("package_outputs", packaging_node)
    workflow.add_node("finalize_job", finalize_job_node)

    # Define edges
    workflow.set_entry_point("initialize_job")
    workflow.add_edge("initialize_job", "validate_input")
    workflow.add_edge("validate_input", "research")
    workflow.add_edge("research", "verify_facts")
    workflow.add_edge("verify_facts", "write_script")
    workflow.add_edge("write_script", "create_storyboard")
    workflow.add_edge("create_storyboard", "plan_visuals")
    workflow.add_edge("plan_visuals", "discover_assets")
    workflow.add_edge("discover_assets", "generate_narration")
    workflow.add_edge("generate_narration", "render_video")
    workflow.add_edge("render_video", "quality_check")

    # Conditional routing from QA
    workflow.add_conditional_edges(
        "quality_check",
        route_after_qa,
        {
            "repair_or_retry": "repair_or_retry",
            "package_outputs": "package_outputs"
        }
    )

    workflow.add_edge("repair_or_retry", "render_video")
    workflow.add_edge("package_outputs", "finalize_job")
    workflow.add_edge("finalize_job", END)

    return workflow.compile()
