import logging
from app.state import StudioState
from app.schemas import StoryboardOutput, StoryboardScene

logger = logging.getLogger("ai_youtube_studio.agents.storyboard")

def storyboard_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Storyboard Agent converting script into structured scene storyboard.")
    state.status = "STORYBOARDING"
    state.current_stage = "create_storyboard"
    
    try:
        script = state.script or {}
        script_scenes = script.get("scenes", [])
        
        storyboard_scenes = []
        for s in script_scenes:
            storyboard_scenes.append(StoryboardScene(
                scene_id=s.get("scene_id", 1),
                narration_text=s.get("narration", ""),
                estimated_duration=s.get("duration_seconds", 15.0),
                visual_description=s.get("visual_description", "Technical diagram and animation"),
                animation_instructions="Render smooth Manim vector graphics with zoom-in transition and text overlay.",
                on_screen_text=s.get("on_screen_text", ""),
                background_requirements="Dark elegant gradient background (#0F172A to #1E293B)",
                asset_requirements=["diagram_background.png"],
                transition_instructions="FadeIn with 0.5s duration",
                aspect_ratio_requirements="16:9" if state.input_config.output_format in ["long_form", "both"] else "9:16",
                source_references=[]
            ))
            
        storyboard = StoryboardOutput(
            job_id=state.job_id,
            scenes=storyboard_scenes
        )
        
        state.storyboard = storyboard.model_dump()
        state.execution_timing["create_storyboard"] = 1.0
        logger.info(f"[{state.job_id}] Storyboard created successfully with {len(storyboard_scenes)} scenes.")
    except Exception as e:
        logger.error(f"[{state.job_id}] Storyboard generation failed: {e}")
        state.error_details = str(e)
        state.retry_counts["create_storyboard"] = state.retry_counts.get("create_storyboard", 0) + 1
        
    return state
