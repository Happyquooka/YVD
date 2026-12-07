import json,subprocess
from pathlib import Path
from app.state import StudioState
def quality_assurance_node(state:StudioState)->StudioState:
 state.status="QA";out=state.render_manifest.get("outputs",{})
 if not out:raise RuntimeError("No Manim outputs.")
 checked={}
 for key,path in out.items():
  if not Path(path).is_file() or Path(path).stat().st_size<100000:raise RuntimeError(f"Missing or undersized video: {path}")
  r=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_type,width,height","-of","json",path],check=True,capture_output=True,text=True);d=json.loads(r.stdout);types={x.get("codec_type") for x in d.get("streams",[])}
  if not {"video","audio"}.issubset(types) or float(d.get("format",{}).get("duration",0))<5:raise RuntimeError(f"Invalid audio/video or duration: {path}")
  checked[key]=d
 state.qa_results={"passed":True,"checked_outputs":checked,"engine":"Manim","audio_muxed":True};return state
