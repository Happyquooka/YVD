from pydantic import BaseModel,Field
class JobInputConfig(BaseModel):
 topic:str;duration_minutes:int=3;content_style:str="explainer";output_format:str="both";language:str="en";narration_voice:str="en-US-AriaNeural";quality_preset:str="ultra";job_id:str
class StudioState(BaseModel):
 job_id:str;input_config:JobInputConfig;status:str="QUEUED";error_details:str|None=None
 research_data:dict=Field(default_factory=dict);script:dict=Field(default_factory=dict);storyboard:dict=Field(default_factory=dict);narration_manifest:dict=Field(default_factory=dict);render_manifest:dict=Field(default_factory=dict);qa_results:dict=Field(default_factory=dict);package_manifest:dict=Field(default_factory=dict)
