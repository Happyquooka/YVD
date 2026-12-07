import logging
from app.state import StudioState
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

logger = logging.getLogger("ai_youtube_studio.graph.workflow")

def initialize_job_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Initializing job workflow.")
    state.status = "INITIALIZED"
    state.current_stage = "initialize_job"
    return state

def validate_input_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Validating input configuration.")
    state.status = "VALIDATING"
    state.current_stage = "validate_input"
    return state

def repair_or_retry_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Evaluating repair or retry policies.")
    state.status = "REPAIRING"
    state.current_stage = "repair_or_retry"
    return state

def finalize_job_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Finalizing video generation job.")
    state.status = "COMPLETED"
    state.current_stage = "finalize_job"
    return state

def route_after_qa(state: StudioState) -> str:
    qa = state.qa_results or {}
    if not qa.get("checks_passed", True):
        retries = state.retry_counts.get("repair", 0)
        if retries < 2:
            state.retry_counts["repair"] = retries + 1
            return "repair_or_retry"
    return "package_outputs"
