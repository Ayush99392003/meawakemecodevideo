from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Literal, Dict, Any
from pydantic import BaseModel, Field


class SlideBlueprint(BaseModel):
    slide_number: int
    layout_type: Literal["title_hook", "bullet_list", "metric_highlight", "comparison"]
    heading: str
    body_points: List[str] = Field(default_factory=list)
    highlight_value: Optional[str] = None
    comparison_left_title: Optional[str] = None
    comparison_left_points: Optional[List[str]] = None
    comparison_right_title: Optional[str] = None
    comparison_right_points: Optional[List[str]] = None
    narration_text: str
    voice_tone: Optional[str] = None  # excited, serious, curious, balanced


class BlueprintMetadata(BaseModel):
    title: str
    description: str
    tags: List[str] = Field(default_factory=list)
    thumbnail_headline: Optional[str] = None
    thumbnail_prompt: Optional[str] = None


class MediaBlueprint(BaseModel):
    job_id: str
    video_type: Literal["SHORT", "DEEP_DIVE"]
    aspect_ratio: Literal["9:16", "16:9"]
    metadata: BlueprintMetadata
    slides: List[SlideBlueprint]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


@dataclass
class RenderResult:
    video_path: str          # Local path to rendered .mp4
    thumbnail_path: str      # Local path to .png thumbnail (optional for Shorts)
    duration_seconds: float  # Total video length
    success: bool
    error_message: Optional[str] = None


class MediaEngineBase(ABC):
    @abstractmethod
    def render(self, blueprint: MediaBlueprint) -> RenderResult:
        """Renders the media blueprint into an mp4 video with optional thumbnail."""
        pass
