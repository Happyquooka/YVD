from app.state import StudioState
def storyboard_node(state:StudioState)->StudioState:
 state.status="STORYBOARDING"
 if len(state.script.get("scenes",[]))<4:raise RuntimeError("Incomplete script.")
 state.storyboard={"title":state.script.get("title",state.input_config.topic),"scenes":state.script["scenes"]};return state
