"""Build the 15-stage LangGraph workflow.

Stage order:
initialize_job -> validate_input -> research -> verify_facts -> write_script
-> create_storyboard -> plan_visuals -> discover_assets -> generate_narration
-> render_long_form -> render_shorts -> quality_check -> repair_or_retry
-> package_outputs -> finalize_job
"""

from __future__ import annotations

import logging
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.config import Settings
from app.graph import routing
from app.graph.checkpointing import build_checkpointer
from app.graph.nodes import PipelineNodes
from app.state import StudioState

logger = logging.getLogger(__name__)

STAGES = (
    "initialize_job",
    "validate_input",
    "research",
    "verify_facts",
    "write_script",
    "create_storyboard",
    "plan_visuals",
    "discover_assets",
    "generate_narration",
    "render_long_form",
    "render_shorts",
    "quality_check",
    "repair_or_retry",
    "package_outputs",
    "finalize_job",
)


def build_workflow(settings: Settings, nodes: PipelineNodes) -> Any:
    builder = StateGraph(StudioState)

    handlers = {
        "initialize_job": nodes.initialize_job,
        "validate_input": nodes.validate_input,
        "research": nodes.research_stage,
        "verify_facts": nodes.verify_facts,
        "write_script": nodes.write_script,
        "create_storyboard": nodes.create_storyboard,
        "plan_visuals": nodes.plan_visuals,
        "discover_assets": nodes.discover_assets,
        "generate_narration": nodes.generate_narration,
        "render_long_form": nodes.render_long_form,
        "render_shorts": nodes.render_shorts,
        "quality_check": nodes.quality_check,
        "repair_or_retry": nodes.repair_or_retry,
        "package_outputs": nodes.package_outputs,
        "finalize_job": nodes.finalize_job,
    }
    for stage in STAGES:
        builder.add_node(stage, nodes.stage(stage, handlers[stage]))

    builder.add_edge(START, "initialize_job")
    builder.add_edge("initialize_job", "validate_input")
    builder.add_conditional_edges("validate_input", routing.route_after_validate)
    builder.add_conditional_edges("research", routing.next_or_finalize("verify_facts"))
    builder.add_conditional_edges("verify_facts", routing.next_or_finalize("write_script"))
    builder.add_conditional_edges("write_script", routing.next_or_finalize("create_storyboard"))
    builder.add_conditional_edges("create_storyboard", routing.next_or_finalize("plan_visuals"))
    builder.add_conditional_edges("plan_visuals", routing.next_or_finalize("discover_assets"))
    builder.add_conditional_edges("discover_assets", routing.next_or_finalize("generate_narration"))
    builder.add_conditional_edges("generate_narration", routing.route_after_narration)
    builder.add_conditional_edges("render_long_form", routing.route_after_long_form)
    builder.add_conditional_edges("render_shorts", routing.route_after_shorts)
    builder.add_conditional_edges("quality_check", routing.route_after_quality)
    builder.add_conditional_edges("repair_or_retry", routing.route_after_repair)
    builder.add_edge("package_outputs", "finalize_job")
    builder.add_edge("finalize_job", END)

    graph = builder.compile(checkpointer=build_checkpointer(settings))
    logger.info("Compiled workflow with %s stages", len(STAGES))
    return graph
