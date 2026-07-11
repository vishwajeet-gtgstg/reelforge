"""Canonical pipeline data models — the contracts that flow between agents.

These mirror docs/contracts/*.schema.json. Every A2A DataPart exchanged between
agents is one of these (or a list of them), serialised as JSON. Media is NEVER
inlined here — it travels as AssetRef.uri (FilePart{uri}).

Design note: fields use ms timestamps (int) for sub-second alignment; ratios are
0..1 floats (matches YouTube Analytics elapsedVideoTimeRatio/audienceWatchRatio).
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

from reelforge.core.ids import clip_id, reel_id

# --------------------------------------------------------------------------- #
# Assets
# --------------------------------------------------------------------------- #


class AssetRef(BaseModel):
    """A handle to content-addressed media in the asset store."""

    asset_id: str  # == sha256 hex
    tenant_id: str
    kind: Literal["video", "audio", "image", "reel", "thumb", "data"]
    mime: str = "application/octet-stream"
    size_bytes: int = 0
    original_name: str = ""
    uri: str = ""  # asset://<asset_id> (internal) or https:// (cross-boundary)
    duration_ms: int | None = None
    width: int | None = None
    height: int | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# --------------------------------------------------------------------------- #
# Transcription
# --------------------------------------------------------------------------- #


class Word(BaseModel):
    start_ms: int
    end_ms: int
    text: str
    lang: str | None = None  # for code-switched (Hinglish) segments
    score: float | None = None


class TranscriptSegment(BaseModel):
    seg_id: str
    start_ms: int
    end_ms: int
    text: str
    speaker: str | None = None
    words: list[Word] = Field(default_factory=list)


class Diarization(BaseModel):
    speakers: list[str] = Field(default_factory=list)
    # Speaker turns: (start_ms, end_ms, speaker_label). Real diarization fills this;
    # the transcription agent assigns speakers to transcript segments by time overlap.
    turns: list[tuple[int, int, str]] = Field(default_factory=list)


class Transcript(BaseModel):
    asset_id: str
    segments: list[TranscriptSegment] = Field(default_factory=list)
    detected_langs: list[str] = Field(default_factory=list)
    diarization: Diarization = Field(default_factory=Diarization)


# --------------------------------------------------------------------------- #
# Active speaker / vision
# --------------------------------------------------------------------------- #


class ReframeHint(BaseModel):
    """How to crop a landscape frame to 9:16 while keeping the active speaker."""

    crop_x: float = 0.5  # 0..1 horizontal center
    crop_y: float = 0.5  # 0..1 vertical center
    scale: float = 1.0
    confidence: float = 1.0


class SpeakerTrack(BaseModel):
    track_id: str
    speaker: str | None
    is_active: list[tuple[int, int]] = Field(default_factory=list)  # [start_ms, end_ms]
    reframe_hint: ReframeHint = Field(default_factory=ReframeHint)


class SpeakerTracks(BaseModel):
    tracks: list[SpeakerTrack] = Field(default_factory=list)


class SceneSegment(BaseModel):
    seg_id: str
    start_ms: int
    end_ms: int
    shot_type: str = "unknown"
    scene_label: str = ""
    keywords: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Clips & scoring
# --------------------------------------------------------------------------- #


class ClipCandidate(BaseModel):
    clip_id: str = Field(default_factory=clip_id)
    start_ms: int
    end_ms: int
    hook_text: str = ""
    body_text: str = ""
    cta_text: str = ""
    why: list[str] = Field(default_factory=list)  # human-readable rationale
    score_breakdown: dict[str, float] = Field(default_factory=dict)


class ViralityFactor(BaseModel):
    name: str  # e.g. "hook_strength", "pacing", "face_time"
    weight: float
    value: float  # 0..1
    explanation: str = ""


class ScoredClip(BaseModel):
    clip_id: str
    score: float = Field(ge=0, le=100)  # composite 0..100
    factors: list[ViralityFactor] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    candidate: ClipCandidate = Field(default_factory=lambda: ClipCandidate(start_ms=0, end_ms=0))


# --------------------------------------------------------------------------- #
# Rendered reel
# --------------------------------------------------------------------------- #


class Caption(BaseModel):
    start_ms: int
    end_ms: int
    words: list[str] = Field(default_factory=list)
    word_times: list[list[int]] | None = None  # [[start_ms, end_ms], ...] reel-local, for karaoke
    style: str = "default"
    emoji: str | None = None
    face_safe: bool = True


class Broll(BaseModel):
    in_ms: int
    out_ms: int
    source: Literal["gen", "source", "stock"] = "gen"
    uri: str = ""


class ReelManifest(BaseModel):
    reel_id: str = Field(default_factory=reel_id)
    source_job_id: str = ""
    sha256: str = ""
    duration_ms: int = 0
    fps: float = 30.0
    codec: str = "h264"
    width: int = 1080
    height: int = 1920
    lufs: float | None = None
    captions: list[Caption] = Field(default_factory=list)
    broll: list[Broll] = Field(default_factory=list)
    hook: dict = Field(default_factory=dict)  # {text, ms_range, kind}
    cta: dict = Field(default_factory=dict)  # {text, ms_range, link_in_bio}
    reframes: list[dict] = Field(default_factory=list)
    language: str = "en"
    policy_checks: list[dict] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Retention & learning
# --------------------------------------------------------------------------- #


class RetentionPoint(BaseModel):
    elapsed_ratio: float  # 0..1
    watch_ratio: float  # audienceWatchRatio


class RetentionSnapshot(BaseModel):
    video_id: str
    channel_id: str
    curve: list[RetentionPoint] = Field(default_factory=list)
    relative_retention: float | None = None
    spikes: list[tuple[float, float]] = Field(default_factory=list)  # (elapsed_ratio, watch_ratio)
    aligned_moments: list[dict] = Field(default_factory=list)  # spike/drop -> transcript moment
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChannelProfile(BaseModel):
    channel_id: str
    version: int = 1
    avg_hook_len_ms: int = 2500
    pacing_cuts_per_min: float = 12.0
    target_durations_ms: list[int] = Field(default_factory=lambda: [30000, 45000, 60000])
    topic_affinity: dict[str, float] = Field(default_factory=dict)
    top_hooks: list[str] = Field(default_factory=list)
    caption_style: str = "word_karaoke"
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# --------------------------------------------------------------------------- #
# Publishing
# --------------------------------------------------------------------------- #


class Snippet(BaseModel):
    title: str = ""
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    category_id: str = "22"  # YT People & Blogs


class PublishRequest(BaseModel):
    reel_ref: AssetRef
    thumb_ref: AssetRef | None = None
    snippet: Snippet = Field(default_factory=Snippet)
    platform: Literal["youtube", "instagram", "dryrun"] = "dryrun"
    privacy: Literal["public", "unlisted", "private"] = "private"
    schedule_at: datetime | None = None  # UTC
    channel_id: str = ""
    bio_link: str = ""  # for IG link-in-bio CTA
    hook: str = ""  # first-line hook (for description/caption templating)
    body: str = ""  # body text (for description/caption templating)


class PublishResult(BaseModel):
    platform: str
    external_id: str | None = None
    status: Literal["published", "scheduled", "dryrun", "failed"] = "dryrun"
    posted_at: datetime | None = None
    quota_used: int = 0
    detail: str = ""


# --------------------------------------------------------------------------- #
# Generation-from-scratch pipeline (trend -> script -> voice -> avatar -> reel)
# --------------------------------------------------------------------------- #


class TrendSignal(BaseModel):
    text: str
    source: str = ""           # reddit | youtube | gdelt | pytrends | curated
    score: float = 0.0         # normalized momentum 0..1
    url: str = ""
    fetched_at: datetime | None = None


class TrendReport(BaseModel):
    niche: str = ""
    rising_hooks: list[str] = Field(default_factory=list)
    trending_topics: list[TrendSignal] = Field(default_factory=list)
    trending_formats: list[str] = Field(default_factory=list)
    breaking_news: list[TrendSignal] = Field(default_factory=list)
    suggested_audio_names: list[str] = Field(default_factory=list)  # curated (audio isn't API-available)
    fetched_at: datetime | None = None


class Script(BaseModel):
    """A generated short-form script (hook + body beats + CTA + shot directions)."""

    title: str = ""
    language: str = "en"
    niche: str = ""
    hook: str = ""                         # first-line hook (<=12 words)
    body_sections: list[str] = Field(default_factory=list)  # beats
    cta: str = "Follow for more."
    full_text: str = ""                    # hook + body + cta (for TTS)
    target_duration_ms: int = 45_000
    shot_prompts: list[str] = Field(default_factory=list)  # B-roll prompts per beat
    hashtags: list[str] = Field(default_factory=list)
    # Animated character mode (avatar_mode="animated_character"):
    character_prompt: str = ""   # Flux prompt for the character image
    scene_prompt: str = ""       # LTX motion prompt (how the character moves)
    scenes: list[dict] = Field(default_factory=list)  # multi-scene: [{character_prompt, motion_prompt, dialogue, duration_s}]


# --------------------------------------------------------------------------- #
# Scene-level typed models (Phase 2: replaces untyped scene dicts)
# --------------------------------------------------------------------------- #


class SceneType(str, Enum):
    ENTRANCE = "entrance"
    REACTION = "reaction"
    CONFLICT = "conflict"
    RESOLUTION = "resolution"
    CELEBRATION = "celebration"
    DIALOGUE = "dialogue"
    CTA = "cta"


class Scene(BaseModel):
    """A single scene in a multi-scene reel. Typed + validated (replaces untyped dicts)."""

    scene_type: SceneType = SceneType.DIALOGUE
    character_name: str = ""
    character_prompt: str = ""     # full Flux image prompt (character + setting)
    motion_prompt: str = ""        # Wan/Kling motion description
    dialogue: str = ""             # VO text for this scene (→ TTS)
    duration_s: float = 5.0


class SceneClip(BaseModel):
    """A rendered scene clip: video + per-scene VO, ready for assembly."""

    scene_index: int = 0
    video_ref: dict[str, Any] = Field(default_factory=dict)   # AssetRef (video with audio baked in)
    vo_ref: dict[str, Any] | None = None                     # AssetRef (standalone VO audio)
    duration_s: float = 0.0
    status: str = "pending"        # pending | rendered | failed


# --------------------------------------------------------------------------- #
# Mood Mashup pipeline (trending music + movie scenes + feedback loop)
# --------------------------------------------------------------------------- #


class TrackRef(BaseModel):
    """A music track discovered for mood mashup."""
    name: str = ""
    artist: str = ""
    spotify_uri: str = ""
    preview_url: str = ""         # 30s MP3 preview
    bpm: float = 0.0
    valence: float = 0.0          # 0=sad, 1=happy
    energy: float = 0.0           # 0=calm, 1=energetic
    mood: str = ""                # sad | motivational | romantic | energetic


class SceneRef(BaseModel):
    """A movie scene selected for mood mashup."""
    movie_title: str = ""
    rating: float = 0.0
    trailer_url: str = ""         # YouTube trailer URL
    video_path: str = ""          # local path to downloaded clip
    emotional_keywords: list[str] = Field(default_factory=list)
    duration_s: float = 0.0


class BeatInfo(BaseModel):
    """Beat analysis result for beat-synced editing."""
    tempo: float = 0.0            # BPM
    beat_times: list[float] = Field(default_factory=list)  # cut points in seconds
    energy_curve: list[float] = Field(default_factory=list)


class FeedbackReport(BaseModel):
    """Performance feedback from YT + IG for the learning loop."""
    video_id: str = ""
    yt_retention_score: float = 0.0     # average audienceWatchRatio
    yt_ctr: float = 0.0
    yt_impressions: int = 0
    ig_views: int = 0
    ig_saves: int = 0
    ig_shares: int = 0
    ig_reach: int = 0
    mistakes: list[str] = Field(default_factory=list)  # ["early_drop", "low_ctr", "no_saves"]
    insights: list[str] = Field(default_factory=list)  # ["hook_at_5s_retained", "saves_high"]

