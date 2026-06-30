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


# Ordered happy-path steps (terminal/handling states excluded).
STEPS = [
    "ingest", "transcribe", "active_speaker", "segment",
    "discover", "score", "select", "review",
    "compose", "thumbnail", "publish",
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


class Job(BaseModel):
    job_id: str = Field(default_factory=job_id)
    tenant_id: str = "self"
    channel_id: str = ""
    state: JobState = JobState.SUBMITTED
    idempotency_key: str = ""
    source_path: str = ""
    source_uri: str = ""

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

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    def touch(self) -> None:
        self.updated_at = _utcnow()
