import logging
from app.state import StudioState
from app.schemas import ScriptOutput, ScriptScene

logger = logging.getLogger("ai_youtube_studio.agents.script_writer")

def script_writer_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Script Writing Agent generating structured video script.")
    state.status = "SCRIPTING"
    state.current_stage = "write_script"
    
    try:
        topic = state.input_config.topic
        duration = state.input_config.duration_minutes
        num_scenes = max(3, duration * 2) # ~2 scenes per minute
        
        scenes = []
        scenes.append(ScriptScene(
            scene_id=1,
            heading="Introduction & Hook",
            narration=f"Welcome to today's deep dive into {topic}. Have you ever wondered how foundational paradigms shape our technological landscape? Today, we uncover the exact mechanics.",
            visual_description="Dynamic title animation with glowing neon typography and particle background.",
            duration_seconds=15.0,
            on_screen_text=f"Mastering {topic}"
        ))
        
        for i in range(2, num_scenes):
            scenes.append(ScriptScene(
                scene_id=i,
                heading=f"Core Concept Part {i}",
                narration=f"Examining dimension {i} of {topic}, we observe robust architectural integration, ensuring high performance, fault tolerance, and seamless modular scalability.",
                visual_description="Animated architectural diagram illustrating interactive data flow and vector transformations.",
                duration_seconds=20.0,
                on_screen_text=f"Principle {i}: Scalability"
            ))
            
        scenes.append(ScriptScene(
            scene_id=num_scenes,
            heading="Conclusion & Call to Action",
            narration=f"In summary, {topic} represents a paradigm shift in modern engineering. If you found this breakdown valuable, be sure to like, subscribe, and drop your thoughts in the comments below.",
            visual_description="Cinematic closing credits with call to action badges and brand watermark.",
            duration_seconds=15.0,
            on_screen_text="Subscribe for More"
        ))
        
        script = ScriptOutput(
            title=f"The Complete Guide to {topic}",
            hook=f"Discover how {topic} revolutionizes modern systems.",
            scenes=scenes,
            conclusion="Thank you for watching this comprehensive technical breakdown.",
            call_to_action="Like and Subscribe for weekly AI & Engineering deep dives."
        )
        
        state.script = script.model_dump()
        state.execution_timing["write_script"] = 1.5
        logger.info(f"[{state.job_id}] Script generated successfully with {len(scenes)} scenes.")
    except Exception as e:
        logger.error(f"[{state.job_id}] Script generation failed: {e}")
        state.error_details = str(e)
        state.retry_counts["write_script"] = state.retry_counts.get("write_script", 0) + 1
        
    return state
