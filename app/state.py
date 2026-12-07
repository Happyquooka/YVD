from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from app.schemas import JobInputConfig

class StudioState(BaseModel):
    job_id: str
    input_config: Optional[JobInputConfig] = None
    
    # Execution status & metrics
    status: str = "INITIALIZED"
    current_stage: str = "initialize_job"
    retry_counts: Dict[str, int] = Field(default_factory=dict)
    error_details: Optional[str] = None
    execution_timing: Dict[str, float] = Field(default_factory=dict)
    
    # Agent artifacts
    research_data: Optional[Dict[str, Any]] = None
    verified_claims: Optional[Dict[str, Any]] = None
    script: Optional[Dict[str, Any]] = None
    storyboard: Optional[Dict[str, Any]] = None
    visual_plan: Optional[Dict[str, Any]] = None
    asset_manifest: Optional[Dict[str, Any]] = None
    narration_manifest: Optional[Dict[str, Any]] = None
    render_manifest: Optional[Dict[str, Any]] = None
    qa_results: Optional[Dict[str, Any]] = None
    package_manifest: Optional[Dict[str, Any]] = None
