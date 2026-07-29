"""Job model + state machine definitions.

A Job is the canonical object that flows through the pipeline. Every step mutates
it and persists it (control/store.py), so a crashed/resumed process picks up at the
last completed step. ``idempotency_key`` dedupes CreateVideo; derived artifacts carry
a ``dedupe_key`` so re-runs of completed steps are short-circuited.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from reelforge.core.ids import job_id


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobState(str, Enum):
    SUBMITTED = "submitted"
    VALIDATING = "validating"
    INGESTING = "ingesting"
    TRANSCRIBING = "transcribing"
    TRACKING_SPEAKERS = "tracking_speakers"
    SEGMENTING = "segmenting"
    DISCOVERING = "discovering"
    SCORING = "scoring"
    SELECTING = "selecting"
    AWAITING_REVIEW = "awaiting_review"  # INPUT_REQUIRED
    COMPOSING = "composing"
    THUMBNAILING = "thumbnailing"
    PUBLISHING = "publishing"
    COMPLETED = "completed"
    SCHEDULED = "scheduled"
    FAILED = "failed"
    REJECTED = "rejected"
    CANCELED = "canceled"
    INPUT_REQUIRED = "input_required"
    # Generation-from-scratch pipeline
    RESEARCHING = "researching"
    SCRIPTING = "scripting"
    VOICEOVER = "voiceover"
    AVATAR_GEN = "avatar_gen"
    BROLL_GEN = "broll_gen"
    GEN_COMPOSING = "gen_composing"
    PENDING_EXTERNAL = "pending_external"  # G5: waiting on a hosted-API webhook


class JobKind(str, Enum):
    REPURPOSE = "repurpose"   # long video -> clips -> reels
    GENERATE = "generate"     # idea/trend -> script -> voice -> avatar -> reel
    MOOD_MASHUP = "mood_mashup"  # trending music + movie scenes -> beat-synced reel


# Ordered happy-path steps (terminal/handling states excluded).
STEPS = [
    "ingest", "transcribe", "active_speaker", "segment",
    "discover", "score", "select", "review",
    "compose", "thumbnail", "publish",
]

# Generation-from-scratch pipeline steps.
GENERATE_STEPS = [
    "trend_research", "script", "voiceover", "scene_render",
    "assemble", "quality_check", "thumbnail", "review", "publish",
]

# Mood mashup pipeline steps.
MOOD_MASHUP_STEPS = [
    "music_discover", "scene_select", "beat_analyze",
    "compose", "quality_check", "thumbnail", "review", "publish",
]

TERMINAL = {JobState.COMPLETED, JobState.SCHEDULED, JobState.FAILED,
            JobState.REJECTED, JobState.CANCELED}


class JobPrefs(BaseModel):
    target_platforms: list[str] = Field(default_factory=lambda: ["youtube", "instagram"])
    aspect: str = "9:16"
    target_durations_ms: list[int] = Field(default_factory=lambda: [30000, 45000, 60000])
    language: str | None = None
    caption_style: str = "word_karaoke"
    hook_count: int = 1
    cta_text: str = "Follow for more."
    max_per_source: int = 3
    dry_run: bool = True
    auto_publish: bool = False
    privacy: str = "private"


class StepCursor(BaseModel):
    current_step: str = "ingest"
    completed_steps: list[str] = Field(default_factory=list)
    last_step_task_id: str | None = None


class ReelRecord(BaseModel):
    reel_id: str
    clip_id: str
    asset_id: str = ""
    video_uri: str = ""
    thumbnail_asset_id: str = ""
    manifest: dict[str, Any] = Field(default_factory=dict)
    score: float = 0.0
    sha256: str = ""


class PublishState(BaseModel):
    reel_id: str
    platform: str
    status: str = "pending"
    external_id: str | None = None
    scheduled_at: str | None = None
    posted_at: str | None = None
    detail: str = ""


class JobError(BaseModel):
    code: str
    message: str
    step: str = ""
    retriable: bool = False


class CostAccrued(BaseModel):
    usd_estimate: float = 0.0
    tokens: int = 0
    model_calls: int = 0


class GeneratePrefs(BaseModel):
    niche: str = ""
    language: str = "hi"
    tone: str = "engaging"             # engaging | funny | motivational | educational | shocking
    voice_id: str = ""                 # ElevenLabs voice id (empty = provider default)
    avatar_gender: str = "male"        # male | female — face + voice must match
    avatar_mode: str = "talking_head"  # talking_head | animated_character
    scene_visual: str = "avatar"       # avatar (IMAGE_GEN+AVATAR) | video_gen (Seedance scenes)
    trend_topic: str = ""              # hot topic (from ContentDiscovery) to seed the script
    character_name: str = ""           # for animated mode: "hulk" | "doraemon" | "samosa" | custom
    avatar_face_asset_id: str = ""     # consent="owner" channel face (G2)
    music_asset_id: str = ""           # optional royalty-free bed (G6)
    cost_ceiling_usd: float = 3.0
    target_duration_ms: int = 45_000
    target_platforms: list[str] = Field(default_factory=lambda: ["youtube", "instagram"])
    auto_publish: bool = False


class ExternalRequest(BaseModel):
    """A submitted hosted-API call, persisted so a crashed/resumed step re-polls
    instead of re-submitting (no double-spend)."""

    step: str
    provider: str            # replicate | fal | elevenlabs | runway | heygen
    request_id: str
    chunk_index: int = 0
    status: str = "submitted"   # submitted | succeeded | failed | timed_out
    cost_usd: float = 0.0
    output_asset_id: str = ""
    submitted_at: datetime = Field(default_factory=_utcnow)


class Job(BaseModel):
    job_id: str = Field(default_factory=job_id)
    tenant_id: str = "self"
    channel_id: str = ""
    state: JobState = JobState.SUBMITTED
    idempotency_key: str = ""
    source_path: str = ""
    source_uri: str = ""
    kind: JobKind = JobKind.REPURPOSE

    prefs: JobPrefs = Field(default_factory=JobPrefs)

    # Asset refs produced by each step (serialized AssetRef / data objects)
    normalized_ref: dict[str, Any] | None = None
    audio_ref: dict[str, Any] | None = None
    transcript: dict[str, Any] | None = None  # serialized Transcript
    speaker_tracks: dict[str, Any] | None = None
    segments: list[dict[str, Any]] = Field(default_factory=list)
    audio_events: dict[str, Any] = Field(default_factory=dict)
    channel_profile: dict[str, Any] = Field(default_factory=dict)

    clip_candidates: list[dict[str, Any]] = Field(default_factory=list)
    scored_clips: list[dict[str, Any]] = Field(default_factory=list)
    selected_clip_ids: list[str] = Field(default_factory=list)

    reels: list[ReelRecord] = Field(default_factory=list)
    publish_state: list[PublishState] = Field(default_factory=list)

    step_cursor: StepCursor = Field(default_factory=StepCursor)
    error: JobError | None = None
    cost_accrued: CostAccrued = Field(default_factory=CostAccrued)

    # --- generation-from-scratch pipeline (kind == GENERATE) --- #
    generate_prefs: GeneratePrefs = Field(default_factory=GeneratePrefs)
    trend_signals: dict[str, Any] | None = None       # serialized TrendReport
    script: dict[str, Any] | None = None               # serialized Script
    voiceover_ref: dict[str, Any] | None = None        # serialized AssetRef (audio)
    voiceover_duration_ms: int = 0
    avatar_ref: dict[str, Any] | None = None           # serialized AssetRef (talking-head video)
    broll_refs: list[dict[str, Any]] = Field(default_factory=list)
    music_ref: dict[str, Any] | None = None
    external_requests: list[ExternalRequest] = Field(default_factory=list)
    # Phase 2: dedicated fields for multi-scene generation (replaces broll_refs overload)
    scene_clips: list[dict[str, Any]] = Field(default_factory=list)  # serialized SceneClip list
    captions: list[dict[str, Any]] = Field(default_factory=list)     # persisted (was lost on resume)
    story_template: str = ""                                        # which template was used
    # Mood mashup pipeline (kind == MOOD_MASHUP)
    mood: str = ""                                                    # sad | motivational | romantic | energetic
    music_track: dict[str, Any] | None = None                       # serialized TrackRef
    movie_scene: dict[str, Any] | None = None                       # serialized SceneRef
    beat_info: dict[str, Any] | None = None                         # serialized BeatInfo
    feedback_report: dict[str, Any] | None = None                   # serialized FeedbackReport

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    def touch(self) -> None:
        self.updated_at = _utcnow()
