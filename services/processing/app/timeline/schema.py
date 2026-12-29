"""Typed, versioned timeline schema.

The timeline is the authoritative description of the intended edit.
The renderer only ever executes a validated `Timeline` instance — it
never interprets free-form instructions or model output directly.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

TIMELINE_SCHEMA_VERSION = 1

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class ColorAdjustment(BaseModel):
    exposure: float = Field(default=0.0, ge=-1.0, le=1.0)
    contrast: float = Field(default=0.0, ge=-0.9, le=1.0)
    saturation: float = Field(default=0.0, ge=-1.0, le=2.0)
    temperature: float = Field(default=0.0, ge=-1.0, le=1.0)
    lut_path: str | None = None
    lut_name: str | None = None
    lut_intensity: float = Field(default=1.0, ge=0.0, le=1.0)


class TextOverlay(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    position: Literal["top", "center", "bottom"] = "bottom"
    style_preset: Literal[
        "default",
        "bold_yellow",
        "minimal_white",
        "cinematic_box",
        "neon_cyan",
    ] = "default"
    animation_preset: Literal["none", "pop_in", "fade", "slide_up"] = "none"
    font_size: int = Field(default=0, ge=0, le=120)
    font_color: str = "#FFFFFF"

    @field_validator("font_color")
    @classmethod
    def valid_hex_color(cls, value: str) -> str:
        if not _HEX_COLOR_RE.match(value):
            raise ValueError("font_color must be a 6-digit hex color like #FFFFFF")
        return value.upper()

    @field_validator("text")
    @classmethod
    def nonblank_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("caption text cannot be blank")
        return value

    @field_validator("end_seconds")
    @classmethod
    def end_after_start(cls, v: float, info):
        start = info.data.get("start_seconds")
        if start is not None and v <= start:
            raise ValueError("end_seconds must be greater than start_seconds")
        return v


class AudioAdjustment(BaseModel):
    gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)
    fade_in_seconds: float = Field(default=0.0, ge=0.0, le=10.0)
    fade_out_seconds: float = Field(default=0.0, ge=0.0, le=10.0)


class SemanticMatch(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    confidence: float = Field(ge=0.0, le=1.0)
    model_id: str | None = Field(default=None, max_length=100)
    model_version: str | None = Field(default=None, max_length=50)


class Clip(BaseModel):
    id: str
    source_media_id: str
    source_in_seconds: float = Field(ge=0)
    source_out_seconds: float = Field(gt=0)
    timeline_position_seconds: float = Field(ge=0)
    playback_speed: float = Field(default=1.0, ge=0.25, le=4.0)
    stabilize: bool = False
    reframe_x: float = Field(default=0.5, ge=0, le=1)
    reframe_y: float = Field(default=0.5, ge=0, le=1)
    color: ColorAdjustment = Field(default_factory=ColorAdjustment)
    audio: AudioAdjustment = Field(default_factory=AudioAdjustment)
    transition_in: Literal[
        "none",
        "cut",
        "fade",
        "crossfade",
        "wipeleft",
        "wiperight",
        "slideup",
        "slidedown",
        "dissolve",
    ] = "cut"
    transition_duration_seconds: float = Field(default=0.0, ge=0.0, le=10.0)
    quality_score: float | None = Field(default=None, ge=0, le=1)
    selection_reason: str | None = Field(default=None, max_length=500)
    selection_basis: Literal[
        "technical_heuristics",
        "local_semantic_model+technical_heuristics",
        "user_manual",
    ] = "technical_heuristics"
    semantic_matches: list[SemanticMatch] = Field(default_factory=list)
    user_review_status: Literal["unreviewed", "approved", "flagged"] = "unreviewed"

    @field_validator("source_out_seconds")
    @classmethod
    def out_after_in(cls, v: float, info):
        in_point = info.data.get("source_in_seconds")
        if in_point is not None and v <= in_point:
            raise ValueError("source_out_seconds must be greater than source_in_seconds")
        return v

    @property
    def duration_seconds(self) -> float:
        return (self.source_out_seconds - self.source_in_seconds) / self.playback_speed


class Track(BaseModel):
    id: str
    kind: Literal["video", "audio", "text"]
    clips: list[Clip] = Field(default_factory=list)
    overlays: list[TextOverlay] = Field(default_factory=list)


class ExportSettings(BaseModel):
    width: int = Field(gt=0, le=7680, default=1080)
    height: int = Field(gt=0, le=7680, default=1920)
    frame_rate: float = Field(gt=0, le=120, default=30.0)
    video_codec: str = "libx264"
    audio_codec: str = "aac"
    container: Literal["mp4"] = "mp4"
    crf: int = Field(ge=0, le=51, default=20)


class BackgroundMusic(BaseModel):
    media_path: str | None = None
    media_id: str | None = None
    volume_db: float = Field(default=-8.0, ge=-40.0, le=12.0)
    fade_in_seconds: float = Field(default=1.0, ge=0.0, le=10.0)
    fade_out_seconds: float = Field(default=1.5, ge=0.0, le=10.0)
    ducking_enabled: bool = True
    ducking_attenuation_db: float = Field(default=-12.0, ge=-30.0, le=0.0)
    loop: bool = True


class VoiceoverTrack(BaseModel):
    media_path: str | None = None
    media_id: str | None = None
    volume_db: float = Field(default=0.0, ge=-40.0, le=12.0)
    start_time_seconds: float = Field(default=0.0, ge=0.0)


class Timeline(BaseModel):
    schema_version: int = TIMELINE_SCHEMA_VERSION
    tracks: list[Track] = Field(default_factory=list)
    export_settings: ExportSettings = Field(default_factory=ExportSettings)
    background_music: BackgroundMusic | None = None
    voiceover: VoiceoverTrack | None = None

    @property
    def total_duration_seconds(self) -> float:
        end_times = [
            clip.timeline_position_seconds + clip.duration_seconds
            for track in self.tracks
            for clip in track.clips
        ]
        return max(end_times, default=0.0)
