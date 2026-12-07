import asyncio,os,subprocess
from pathlib import Path
import edge_tts
from app.state import StudioState
def duration(path):
 r=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",path],check=True,capture_output=True,text=True);d=float(r.stdout.strip())
 if d<=0:raise RuntimeError("Invalid TTS duration")
 return d
def stamp(seconds):
 ms=int(round(seconds*1000));h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
 return f"{h:02}:{m:02}:{s:02},{ms:03}"
async def synth(text,path,voice):
 await edge_tts.Communicate(text,voice).save(path)
 if not os.path.isfile(path) or os.path.getsize(path)<256:raise RuntimeError(f"TTS failed: {path}")
def narration_node(state:StudioState)->StudioState:
 state.status="NARRATING";root=Path("workspace")/state.job_id/"audio";root.mkdir(parents=True,exist_ok=True);items=[];cursor=0.;srt=[]
 for s in state.storyboard["scenes"]:
  p=str(root/f"scene_{s['scene_id']:02d}.mp3");asyncio.run(synth(s["narration"],p,state.input_config.narration_voice));d=duration(p)
  item={"scene_id":s["scene_id"],"audio_path":p,"duration":d,"start":cursor,"end":cursor+d,"text":s["narration"]};items.append(item)
  srt.append(f"{len(srt)+1}\n{stamp(cursor)} --> {stamp(cursor+d)}\n{s['narration']}\n")
  cursor+=d
 concat=root/"concat.txt";concat.write_text("".join(f"file '{Path(x['audio_path']).resolve()}'\n" for x in items),encoding="utf-8");combined=str(root/"narration.mp3")
 subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","concat","-safe","0","-i",str(concat),"-c:a","libmp3lame","-b:a","192k",combined],check=True)
 subtitle=Path("output")/state.job_id/"subtitles.srt";subtitle.parent.mkdir(parents=True,exist_ok=True);subtitle.write_text("\n".join(srt),encoding="utf-8")
 state.narration_manifest={"items":items,"combined_audio_path":combined,"total_duration":cursor,"subtitle_path":str(subtitle)};return state
