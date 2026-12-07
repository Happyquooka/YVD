import logging
from app.state import StudioState
from app.schemas import VisualPlan, VisualTheme

logger = logging.getLogger("ai_youtube_studio.agents.visual_planner")

def visual_planner_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Visual Planning Agent configuring theme and scene visuals.")
    state.status = "VISUAL_PLANNING"
    state.current_stage = "plan_visuals"
    
    try:
        storyboard = state.storyboard or {}
        scenes = storyboard.get("scenes", [])
        
        scene_visual_types = {}
        for idx, s in enumerate(scenes):
            if idx == 0:
                scene_visual_types[s.get("scene_id", 1)] = "title_sequence"
            elif idx % 2 == 1:
                scene_visual_types[s.get("scene_id", 1)] = "manim_animation"
            else:
                scene_visual_types[s.get("scene_id", 1)] = "data_chart"
                
        theme = VisualTheme(
            primary_color="#1E293B",
            secondary_color="#38BDF8",
            accent_color="#F43F5E",
            background_color="#0F172A",
            text_color="#F8FAFC",
            font_family="Sans-serif"
        )
        
        plan = VisualPlan(
            theme=theme,
            scene_visual_types=scene_visual_types,
            color_palette=["#1E293B", "#38BDF8", "#F43F5E", "#10B981"]
        )
        
        state.visual_plan = plan.model_dump()
        state.execution_timing["plan_visuals"] = 0.5
        logger.info(f"[{state.job_id}] Visual plan configured successfully.")
    except Exception as e:
        logger.error(f"[{state.job_id}] Visual planning failed: {e}")
        state.error_details = str(e)
        state.retry_counts["plan_visuals"] = state.retry_counts.get("plan_visuals", 0) + 1
        
    return state
