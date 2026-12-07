from ddgs import DDGS
from app.state import StudioState
def research_node(state:StudioState)->StudioState:
 state.status="RESEARCHING";results=[]
 try:
  with DDGS() as ddgs:
   for x in ddgs.text(state.input_config.topic,max_results=8,safesearch="moderate"):
    url=x.get("href") or x.get("url")
    if url:results.append({"title":x.get("title","Source"),"url":url,"snippet":x.get("body","")})
 except Exception as e:raise RuntimeError(f"Live research failed; no fabricated fallback sources: {e}") from e
 if not results:raise RuntimeError("No usable research sources found.")
 state.research_data={"topic":state.input_config.topic,"sources":results};return state
