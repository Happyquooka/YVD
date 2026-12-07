from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

class JobInputConfig(BaseModel):
    topic: str
    duration_minutes: int = 5
    content_style: str = "educational"
    output_format: str = "both"
    language: str = "en"
    narration_voice: str = "en-US-AriaNeural"
    quality_preset: str = "ultra"
    job_id: str

class SourceItem(BaseModel):
    title: str
    url: str
    snippet: str
    retrieved_at: str

class ResearchOutput(BaseModel):
    topic: str
    summary: str
    sources: List[SourceItem] = Field(default_factory=list)
    key_facts: List[str] = Field(default_factory=list)
    statistics: List[str] = Field(default_factory=list)
    confidence_score: float = 0.9

class FactClaim(BaseModel):
    claim: str
    supported: bool
    confidence: float
    source_url: Optional[str] = None
    reasoning: str

class FactVerificationOutput(BaseModel):
    claims: List[FactClaim] = Field(default_factory=list)
    overall_confidence: float = 0.95
    approved: bool = True

class ScriptScene(BaseModel):
    scene_id: int
    heading: str
    narration: str
    visual_description: str
    duration_seconds: float = 10.0
    on_screen_text: str = ""

class ScriptOutput(BaseModel):
    title: str
    hook: str
    scenes: List[ScriptScene] = Field(default_factory=list)
    conclusion: str
    call_to_action: str

class StoryboardScene(BaseModel):
    scene_id: int
    narration_text: str
    estimated_duration: float
    visual_description: str
    animation_instructions: str
    on_screen_text: str
    background_requirements: str
    asset_requirements: List[str] = Field(default_factory=list)
    transition_instructions: str
    aspect_ratio_requirements: str = "16:9"
    source_references: List[str] = Field(default_factory=list)

class StoryboardOutput(BaseModel):
    job_id: str
    scenes: List[StoryboardScene] = Field(default_factory=list)

class VisualTheme(BaseModel):
    primary_color: str = "#1E293B"
    secondary_color: str = "#38BDF8"
    accent_color: str = "#F43F5E"
    background_color: str = "#0F172A"
    text_color: str = "#F8FAFC"
    font_family: str = "Sans-serif"

class VisualPlan(BaseModel):
    theme: VisualTheme = Field(default_factory=VisualTheme)
    scene_visual_types: Dict[int, str] = Field(default_factory=dict)
    color_palette: List[str] = Field(default_factory=lambda: ["#1E293B", "#38BDF8", "#F43F5E"])

class AssetManifestItem(BaseModel):
    asset_id: str
    query: str
    local_path: Optional[str] = None
    source_url: Optional[str] = None
    license_type: str = "Public Domain / CC0"
    is_fallback: bool = False

class AssetManifest(BaseModel):
    assets: List[AssetManifestItem] = Field(default_factory=list)

class NarrationManifestItem(BaseModel):
    scene_id: int
    audio_path: str
    duration: float
    subtitle_start: float
    subtitle_end: float

class NarrationManifest(BaseModel):
    scene_audios: List[NarrationManifestItem] = Field(default_factory=list)
    combined_audio_path: str = ""
    total_duration: float = 0.0

class RenderManifest(BaseModel):
    long_form_path: Optional[str] = None
    shorts_paths: List[str] = Field(default_factory=list)
    thumbnail_path: Optional[str] = None
    subtitle_path: Optional[str] = None
    render_status: str = "PENDING"
