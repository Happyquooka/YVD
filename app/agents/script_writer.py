import json
from app.state import StudioState
from app.providers.llm.gemini import get_llm
def script_writer_node(state:StudioState)->StudioState:
 state.status="WRITING";c=state.input_config
 src="\n".join(f"- {s['title']} | {s['url']} | {s['snippet']}" for s in state.research_data.get("sources",[]))
 prompt=f"""Write an original visual explainer about {c.topic} for a curious beginner. Target {c.duration_minutes} minutes, roughly {c.duration_minutes*125} spoken words. Teach WHY and HOW using analogies and stepwise reveals. No filler, invented statistics, stock footage, or text slides. Every scene needs a concrete vector animation. Create 6-12 scenes. visual_type must be concept, neural_network, graph, vector, matrix, timeline, equation, comparison, or flow. Return ONLY JSON:
{{"title":"...","hook":"...","description":"...","tags":["..."],"conclusion":"...","scenes":[{{"scene_id":1,"title":"...","narration":"spoken explanation","visual_type":"vector","visual_description":"specific geometry and motion","key_points":["..."],"on_screen_text":"short label"}}]}}
EDITORIAL REVIEW:\n{state.research_data.get('editorial_fact_check','')}\nSOURCES:\n{src}"""
 raw=str(get_llm(.65).invoke(prompt).content).strip()
 if raw.startswith(chr(96)*3):raw=raw.split("\n",1)[-1].rsplit(chr(96)*3,1)[0].strip()
 data=json.loads(raw);scenes=data.get("scenes",[])
 if len(scenes)<4:raise RuntimeError("Generated script has fewer than four scenes.")
 allowed={"concept","neural_network","graph","vector","matrix","timeline","equation","comparison","flow"}
 for i,s in enumerate(scenes,1):
  s["scene_id"]=i
  if s.get("visual_type") not in allowed:s["visual_type"]="concept"
  if len(s.get("narration","").split())<12:raise RuntimeError(f"Scene {i} narration too short.")
 state.script=data;return state
