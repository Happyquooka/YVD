import argparse,os,re,sys,uuid
from app.schemas import JobInputConfig,StudioState
from app.graph.nodes import build_video_studio_graph
def main():
 p=argparse.ArgumentParser(description="YVD Manim Explainer Studio");p.add_argument("--topic",required=True);p.add_argument("--duration",type=int,default=3);p.add_argument("--style",default="explainer");p.add_argument("--format",dest="output_format",choices=["long_form","shorts","both"],default="both");p.add_argument("--language",default="en");p.add_argument("--quality",choices=["draft","standard","ultra"],default="ultra");p.add_argument("--voice",default="en-US-AriaNeural");p.add_argument("--job-id",default="");a=p.parse_args()
 if not 1<=a.duration<=12:p.error("--duration must be 1..12")
 if not os.getenv("GEMINI_API_KEY","").strip():p.error("GEMINI_API_KEY required; no mock mode.")
 job=a.job_id or "yvd_"+uuid.uuid4().hex[:10]
 if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}",job):p.error("Invalid job ID")
 cfg=JobInputConfig(topic=a.topic,duration_minutes=a.duration,content_style=a.style,output_format=a.output_format,language=a.language,narration_voice=a.voice,quality_preset=a.quality,job_id=job)
 try:
  result=build_video_studio_graph().invoke(StudioState(job_id=job,input_config=cfg))
  status=result.get("status") if isinstance(result,dict) else result.status
  qa=result.get("qa_results",{}) if isinstance(result,dict) else result.qa_results
  if status!="COMPLETED" or not qa.get("passed"):raise RuntimeError(f"QA failed: {status}; {qa}")
  print(f"SUCCESS: output/{job}")
 except Exception as e:print(f"FAILED: {e}",file=sys.stderr);raise
if __name__=="__main__":main()
