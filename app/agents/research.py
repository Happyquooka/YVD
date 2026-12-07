import logging
from app.state import StudioState
from app.providers.search.duckduckgo import get_search_provider
from app.schemas import ResearchOutput

logger = logging.getLogger("ai_youtube_studio.agents.research")

def research_node(state: StudioState) -> StudioState:
    logger.info(f"[{state.job_id}] Research Agent starting research on topic: {state.input_config.topic}")
    state.status = "RESEARCHING"
    state.current_stage = "research"
    
    try:
        provider = get_search_provider()
        research: ResearchOutput = provider.search(state.input_config.topic)
        state.research_data = research.model_dump()
        state.execution_timing["research"] = 1.2
        logger.info(f"[{state.job_id}] Research completed successfully with {len(research.sources)} sources.")
    except Exception as e:
        logger.error(f"[{state.job_id}] Research failed: {e}")
        state.error_details = str(e)
        state.retry_counts["research"] = state.retry_counts.get("research", 0) + 1
        
    return state
