from app.state import StudioState
from app.providers.llm.gemini import get_llm
def fact_checker_node(state:StudioState)->StudioState:
 state.status="FACT_CHECKING";src=state.research_data.get("sources",[])
 if not src:raise RuntimeError("Fact-checking requires real sources.")
 block="\n".join(f"[{i+1}] {s['title']} | {s['url']}\n{s['snippet']}" for i,s in enumerate(src))
 prompt=f"Review sources for {state.input_config.topic}. Summarize supported points, uncertainty, contradictions, and claims to avoid. Never invent evidence or statistics.\n{block}"
 state.research_data["editorial_fact_check"]=str(get_llm(.1).invoke(prompt).content);return state
