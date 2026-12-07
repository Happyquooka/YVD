import json
from pathlib import Path
from app.state import StudioState
def packaging_node(state:StudioState)->StudioState:
 state.status="PACKAGING";root=Path("output")/state.job_id;root.mkdir(parents=True,exist_ok=True)
 for name,data in [("script.json",state.script),("storyboard.json",state.storyboard),("research.json",state.research_data),("qa_report.json",state.qa_results),("render_manifest.json",state.render_manifest)]:(root/name).write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
 (root/"description.txt").write_text(state.script.get("description",""),encoding="utf-8");(root/"tags.txt").write_text(", ".join(state.script.get("tags",[])),encoding="utf-8")
 state.package_manifest={"job_id":state.job_id,"files":[p.name for p in root.iterdir()],"videos":state.render_manifest.get("outputs",{})};(root/"manifest.json").write_text(json.dumps(state.package_manifest,indent=2),encoding="utf-8");state.status="COMPLETED";return state
