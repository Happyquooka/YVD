from langgraph.graph import StateGraph,END
from app.state import StudioState
from app.agents.research import research_node
from app.agents.fact_checker import fact_checker_node
from app.agents.script_writer import script_writer_node
from app.agents.storyboard import storyboard_node
from app.agents.narration import narration_node
from app.agents.renderer import renderer_node
from app.agents.quality_assurance import quality_assurance_node
from app.agents.packaging import packaging_node
def build_video_studio_graph():
 g=StateGraph(StudioState);nodes=[("research",research_node),("fact_check",fact_checker_node),("script",script_writer_node),("storyboard",storyboard_node),("narration",narration_node),("manim_render",renderer_node),("qa",quality_assurance_node),("package",packaging_node)]
 for n,f in nodes:g.add_node(n,f)
 g.set_entry_point("research")
 for (a,_),(b,_) in zip(nodes,nodes[1:]):g.add_edge(a,b)
 g.add_edge("package",END);return g.compile()
