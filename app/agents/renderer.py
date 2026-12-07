import json,os,subprocess
from pathlib import Path
from app.state import StudioState
def render(scenes,w,h,root,name):
 root.mkdir(parents=True,exist_ok=True);f=root/"scenes.json";f.write_text(json.dumps(scenes,ensure_ascii=False),encoding="utf-8");media=root/"media";env=os.environ.copy();env.update({"YVD_SCENES_FILE":str(f.resolve()),"YVD_WIDTH":str(w),"YVD_HEIGHT":str(h)})
 subprocess.run(["python","-m","manim","render","--media_dir",str(media),"-o",name,"app/render/manim_scene.py","ExplainerScene"],env=env,check=True,timeout=7200)
 hits=list(media.rglob(name+".mp4")) or list(media.rglob("ExplainerScene.mp4"))
 if not hits:raise RuntimeError(f"Manim produced no {name} mp4")
 return str(hits[-1])
def mux(v,a,o):
 subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",v,"-i",a,"-map","0:v:0","-map","1:a:0","-c:v","libx264","-preset","slow","-crf","18","-c:a","aac","-b:a","192k","-shortest","-movflags","+faststart",o],check=True,timeout=7200)
def renderer_node(state:StudioState)->StudioState:
 state.status="RENDERING";root=Path("output")/state.job_id;root.mkdir(parents=True,exist_ok=True);dur={x["scene_id"]:x["duration"] for x in state.narration_manifest["items"]};scenes=[]
 for s in state.storyboard["scenes"]:
  x=dict(s);x["duration"]=dur[s["scene_id"]];scenes.append(x)
 audio=state.narration_manifest["combined_audio_path"];fmt=state.input_config.output_format;quality=state.input_config.quality_preset;w,h={"draft":(854,480),"standard":(1280,720),"ultra":(1920,1080)}[quality];out={}
 if fmt in ("long_form","both"):
  v=render(scenes,w,h,root/"render16x9","long_form");p=str(root/"long_form.mp4");mux(v,audio,p);out["long_form_path"]=p
 if fmt in ("shorts","both"):
  v=render(scenes,h,w,root/"render9x16","shorts");p=str(root/"shorts.mp4");mux(v,audio,p);out["shorts_path"]=p
 state.render_manifest={"status":"RENDERED","engine":"Manim Community Edition","resolution_preset":quality,"outputs":out,"subtitle_path":state.narration_manifest.get("subtitle_path")};return state
