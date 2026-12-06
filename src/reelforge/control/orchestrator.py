"""Orchestrator: the control-plane coordinator.

In Phase 0 it runs the pipeline IN-PROCESS, calling each agent in turn, persisting
the Job after every step. Because state is in the Job (not in the agents), a crash
or restart resumes at the last completed step. The same step handlers will be
driven over real A2A SendMessage/streaming in Phase 5+ via reelforge.a2a — the
logic here is transport-agnostic.

Idempotency: CreateVideo dedupes by idempotency_key; every externalizing action
(publish) is keyed so retries never double-post.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from reelforge.agents import (
    ActiveSpeakerAgent,
    AvatarAgent,
    BrollAgent,
    ChannelProfileAgent,
    ClipDiscoveryAgent,
    GenerationCompositionAgent,
    IngestionAgent,
    PublishingInstagramAgent,
    PublishingYouTubeAgent,
    ReelCompositionAgent,
    RetentionAnalyticsAgent,
    ReviewGatewayAgent,
    ScriptwriterAgent,
    SegmentationAgent,
    ThumbnailAgent,
    TranscriptionAgent,
    TrendResearchAgent,
    ViralityScorerAgent,
    VoiceoverAgent,
)
from reelforge.agents.base import StepContext
from reelforge.core.config import Settings, load_config
from reelforge.core.errors import NonRetriableError, PolicyError
from reelforge.core.ids import new_id
from reelforge.core.logging import bind_job, get_logger
from reelforge.core.types import (
    AssetRef,
    ChannelProfile,
    ClipCandidate,
    PublishRequest,
    RetentionSnapshot,
    SceneSegment,
    ScoredClip,
    Script,
    SpeakerTracks,
    Transcript,
    TrendReport,
)
from reelforge.control.job import (
    GENERATE_STEPS,
    STEPS,
    GeneratePrefs,
    Job,
    JobError,
    JobKind,
    JobPrefs,
    JobState,
    PublishState,
    ReelRecord,
)
from reelforge.control.store import JobStore, get_job_store
from reelforge.data.store import get_asset_store
from reelforge.providers.base import Capability
from reelforge.providers.registry import ProviderRegistry, get_registry
from reelforge.tenant.store import TenantStore, get_tenant_store

log = get_logger("reelforge.control")


class CreateJobRequest(BaseModel):
    source_path: str
    tenant_id: str = "self"
    channel_id: str = ""
    target_platforms: list[str] | None = None
    max_per_source: int = 3
    language: str | None = None
    dry_run: bool | None = None  # overrides Settings.safety.dry_run if set
    auto_publish: bool = False
    idempotency_key: str = ""


class CreateGenerateJobRequest(BaseModel):
    """Generate a reel from scratch: trend -> script -> voice -> avatar -> reel."""

    niche: str
    tenant_id: str = "self"
    channel_id: str = ""
    language: str = "hi"
    tone: str = "engaging"  # engaging | funny | motivational | educational | shocking
    voice_id: str = ""
    duration_ms: int = 45_000
    character_name: str = ""  # animated character mode: "hulk" / "doraemon" / "samosa" / custom
    target_platforms: list[str] | None = None
    dry_run: bool | None = None
    auto_publish: bool = False
    cost_ceiling_usd: float | None = None
    idempotency_key: str = ""


class CreateMoodMashupRequest(BaseModel):
    """Mood mashup: trending music + movie scenes → beat-synced reel."""

    mood: str = "sad"              # sad | motivational | romantic | energetic
    tenant_id: str = "self"
    channel_id: str = ""
    duration_ms: int = 30_000
    movie_path: str = ""           # LOCAL movie file for "movie recap" mode (full movie → 30s story)
    target_platforms: list[str] | None = None
    dry_run: bool | None = None
    auto_publish: bool = False
    cost_ceiling_usd: float | None = None
    idempotency_key: str = ""
    idempotency_key: str = ""


class Orchestrator:
    def __init__(
        self,
        settings: Settings | None = None,
        job_store: JobStore | None = None,
        tenant_store: TenantStore | None = None,
    ) -> None:
        self.settings = settings or load_config()
        self.job_store = job_store or get_job_store(self.settings.paths.db_path)
        self.tenant_store = tenant_store or get_tenant_store(self.settings)

        # Agents (stateless; reused)
        self.ingest = IngestionAgent()
        self.transcribe = TranscriptionAgent()
        self.active_speaker = ActiveSpeakerAgent()
        self.segment = SegmentationAgent()
        self.discover = ClipDiscoveryAgent()
        self.scorer = ViralityScorerAgent()
        self.compose = ReelCompositionAgent()
        self.thumbnail = ThumbnailAgent()
        self.review = ReviewGatewayAgent()
        self.pub_yt = PublishingYouTubeAgent()
        self.pub_ig = PublishingInstagramAgent()
        self.profile_agent = ChannelProfileAgent()
        self.retention = RetentionAnalyticsAgent()
        # Generation-from-scratch pipeline agents
        self.trend = TrendResearchAgent()
        self.scriptwriter = ScriptwriterAgent()
        self.voiceover = VoiceoverAgent()
        self.avatar = AvatarAgent()
        self.broll = BrollAgent()
        self.gen_compose = GenerationCompositionAgent()

    # ------------------------------------------------------------------ #
    def _ctx(self, job: Job) -> StepContext:
        return StepContext(
            registry=get_registry(self.settings, tenant_id=job.tenant_id),
            assets=get_asset_store(),
            settings=self.settings,
            tenant_id=job.tenant_id,
            channel_id=job.channel_id,
            job_id=job.job_id,
            tenant_store=self.tenant_store,
        )

    # ------------------------------------------------------------------ #
    def create_job(self, req: CreateJobRequest) -> Job:
        key = req.idempotency_key or f"{req.tenant_id}:{req.source_path}:{new_id('k')}"
        existing = self.job_store.find_by_idempotency(req.tenant_id, key)
        if existing:
            log.info("job.dedupe", job_id=existing.job_id, idempotency_key=key)
            return existing

        dry = self.settings.safety.dry_run if req.dry_run is None else req.dry_run
        job = Job(
            tenant_id=req.tenant_id, channel_id=req.channel_id,
            idempotency_key=key, source_path=req.source_path,
            source_uri=f"file://{req.source_path}",
            prefs=_build_prefs(req, dry, self.settings),
        )
        job.state = JobState.VALIDATING
        # Policy pre-check
        if not dry and not self.settings.safety.auto_publish and req.auto_publish:
            raise PolicyError("auto_publish requested but safety.auto_publish is false in config.")
        self.job_store.upsert(job)
        log.info("job.created", job_id=job.job_id, dry_run=dry)
        return job

    # ------------------------------------------------------------------ #
    def create_generate_job(self, req: CreateGenerateJobRequest) -> Job:
        key = req.idempotency_key or f"{req.tenant_id}:generate:{req.niche}:{req.voice_id}:{req.duration_ms}"
        existing = self.job_store.find_by_idempotency(req.tenant_id, key)
        if existing:
            log.info("job.dedupe", job_id=existing.job_id, idempotency_key=key)
            return existing

        dry = self.settings.safety.dry_run if req.dry_run is None else req.dry_run
        ceiling = req.cost_ceiling_usd if req.cost_ceiling_usd is not None \
            else self.settings.generate.default_cost_ceiling_usd
        if not dry and not self.settings.safety.auto_publish and req.auto_publish:
            raise PolicyError("auto_publish requested but safety.auto_publish is false in config.")
        job = Job(
            kind=JobKind.GENERATE, tenant_id=req.tenant_id, channel_id=req.channel_id,
            idempotency_key=key, source_path=f"generate://{req.niche}", source_uri="",
            prefs=JobPrefs(dry_run=dry, auto_publish=req.auto_publish, privacy="private",
                           target_platforms=req.target_platforms or ["youtube", "instagram"]),
            generate_prefs=GeneratePrefs(
                niche=req.niche, language=req.language, tone=req.tone, voice_id=req.voice_id,
                cost_ceiling_usd=ceiling, target_duration_ms=req.duration_ms,
                target_platforms=req.target_platforms or ["youtube", "instagram"],
                auto_publish=req.auto_publish,
                character_name=req.character_name,
                avatar_mode="animated_character" if req.character_name else "talking_head",
            ),
        )
        job.state = JobState.VALIDATING
        job.step_cursor.current_step = GENERATE_STEPS[0]
        self.job_store.upsert(job)
        log.info("generate_job.created", job_id=job.job_id, niche=req.niche, dry_run=dry,
                 ceiling=ceiling)
        return job

    # ------------------------------------------------------------------ #
    def create_mood_mashup_job(self, req: CreateMoodMashupRequest) -> Job:
        from reelforge.control.job import MOOD_MASHUP_STEPS

        key = req.idempotency_key or f"{req.tenant_id}:mashup:{req.mood}:{req.duration_ms}"
        existing = self.job_store.find_by_idempotency(req.tenant_id, key)
        if existing:
            log.info("job.dedupe", job_id=existing.job_id, idempotency_key=key)
            return existing

        dry = self.settings.safety.dry_run if req.dry_run is None else req.dry_run
        ceiling = req.cost_ceiling_usd if req.cost_ceiling_usd is not None \
            else self.settings.generate.default_cost_ceiling_usd
        if not dry and not self.settings.safety.auto_publish and req.auto_publish:
            raise PolicyError("auto_publish requested but safety.auto_publish is false in config.")
        job = Job(
            kind=JobKind.MOOD_MASHUP, tenant_id=req.tenant_id, channel_id=req.channel_id,
            idempotency_key=key, source_path=f"mashup://{req.mood}", source_uri="",
            prefs=JobPrefs(dry_run=dry, auto_publish=req.auto_publish, privacy="private",
                           target_platforms=req.target_platforms or ["youtube", "instagram"]),
            generate_prefs=GeneratePrefs(
                niche=req.mood, cost_ceiling_usd=ceiling,
                target_duration_ms=req.duration_ms,
                target_platforms=req.target_platforms or ["youtube", "instagram"],
                auto_publish=req.auto_publish,
            ),
        )
        job.mood = req.mood
        job.state = JobState.VALIDATING
        job.step_cursor.current_step = MOOD_MASHUP_STEPS[0]
        self.job_store.upsert(job)
        log.info("mashup_job.created", job_id=job.job_id, mood=req.mood, dry_run=dry)
        return job

    # ------------------------------------------------------------------ #
    def process(self, job: Job) -> Job:
        """Run steps from the cursor to completion (or a pause), by job kind."""
        if job.kind == JobKind.GENERATE:
            return self._process_generate(job)
        if job.kind == JobKind.MOOD_MASHUP:
            return self._process_mood_mashup(job)
        return self._process_repurpose(job)

    # ------------------------------------------------------------------ #
    def _process_repurpose(self, job: Job) -> Job:
        """Repurpose pipeline: long video -> clips -> reels."""
        ctx = self._ctx(job)
        bind_job(tenant_id=job.tenant_id, job_id=job.job_id)

        # Re-hydrate typed objects from serialized job fields.
        transcript = Transcript.model_validate(job.transcript) if job.transcript else None
        tracks = SpeakerTracks.model_validate(job.speaker_tracks) if job.speaker_tracks else None
        segments = [SceneSegment.model_validate(s) for s in job.segments]
        profile = (
            ChannelProfile.model_validate(job.channel_profile) if job.channel_profile
            else self.profile_agent.read(ctx, job.channel_id)
        )
        candidates = [ClipCandidate.model_validate(c) for c in job.clip_candidates]
        scored = [ScoredClip.model_validate(s) for s in job.scored_clips]
        normalized = AssetRef.model_validate(job.normalized_ref) if job.normalized_ref else None
        audio = AssetRef.model_validate(job.audio_ref) if job.audio_ref else None
        audio_events = job.audio_events or {}

        remaining = STEPS[STEPS.index(job.step_cursor.current_step):] \
            if job.step_cursor.current_step in STEPS else STEPS

        for step in remaining:
            job.state = JobState(_state_for(step))
            job.step_cursor.current_step = step
            self.job_store.upsert(job)
            log.info("job.step.start", step=step, job_id=job.job_id)
            try:
                if step == "ingest":
                    normalized, audio = self.ingest.run(ctx, Path(job.source_path))
                    job.normalized_ref = normalized.model_dump(mode="json")
                    job.audio_ref = audio.model_dump(mode="json")
                elif step == "transcribe":
                    transcript = self.transcribe.run(ctx, audio, lang_hint=job.prefs.language)
                    audio_events = ctx.registry.get(Capability.AUDIO_EVENTS).analyze(audio)
                    job.transcript = transcript.model_dump(mode="json")
                    job.audio_events = audio_events
                elif step == "active_speaker":
                    tracks = self.active_speaker.run(ctx, normalized, transcript)
                    job.speaker_tracks = tracks.model_dump(mode="json")
                elif step == "segment":
                    segments = self.segment.run(ctx, normalized, transcript)
                    job.segments = [s.model_dump(mode="json") for s in segments]
                elif step == "discover":
                    profile = self.profile_agent.read(ctx, job.channel_id)
                    job.channel_profile = profile.model_dump(mode="json")
                    candidates = self.discover.run(ctx, segments, transcript, tracks, profile, audio_events)
                    job.clip_candidates = [c.model_dump(mode="json") for c in candidates]
                elif step == "score":
                    scored = self.scorer.run(ctx, candidates, transcript, profile, tracks)
                    job.scored_clips = [s.model_dump(mode="json") for s in scored]
                elif step == "select":
                    ranked = sorted(scored, key=lambda s: s.score, reverse=True)
                    selected = ranked[: max(1, job.prefs.max_per_source)]
                    job.selected_clip_ids = [s.clip_id for s in selected]
                elif step == "review":
                    sel = [s for s in scored if s.clip_id in set(job.selected_clip_ids)] or scored
                    decision = self.review.run(
                        ctx, sel,
                        auto_approve=job.prefs.auto_publish or self.settings.safety.dry_run,
                    )
                    if not decision.approved:
                        job.state = JobState.INPUT_REQUIRED
                        self.job_store.upsert(job)
                        log.info("job.paused_for_review", job_id=job.job_id)
                        return job
                elif step == "compose":
                    job.reels = []
                    sel = [s for s in scored if s.clip_id in set(job.selected_clip_ids)] or scored
                    for sc in sel:
                        reel_ref, manifest = self.compose.run(ctx, sc, normalized, transcript, tracks)
                        job.reels.append(ReelRecord(
                            reel_id=manifest.reel_id, clip_id=sc.clip_id,
                            asset_id=reel_ref.asset_id, video_uri=reel_ref.uri,
                            manifest=manifest.model_dump(mode="json"),
                            score=sc.score, sha256=manifest.sha256,
                            ))
                elif step == "thumbnail":
                    for reel in job.reels:
                        sc = next((s for s in scored if s.clip_id == reel.clip_id), scored[0] if scored else None)
                        reel_ref = AssetRef(asset_id=reel.asset_id, tenant_id=job.tenant_id,
                                            kind="reel", mime="video/mp4")
                        thumb = self.thumbnail.run(ctx, reel_ref, sc)
                        reel.thumbnail_asset_id = thumb.asset_id
                elif step == "publish":
                    job.publish_state = self._publish(ctx, job, scored)
                # mark completed
                job.step_cursor.completed_steps.append(step)
                job.step_cursor.last_step_task_id = new_id("tsk")
                self.job_store.upsert(job)
                log.info("job.step.done", step=step, job_id=job.job_id)
            except Exception as e:  # noqa: BLE001
                retriable = not isinstance(e, (PolicyError,))
                job.state = JobState.FAILED
                job.error = JobError(code=type(e).__name__, message=str(e), step=step, retriable=retriable)
                self.job_store.upsert(job)
                log.error("job.step.failed", step=step, job_id=job.job_id, error=str(e))
                raise

        job.state = JobState.COMPLETED
        self.job_store.upsert(job)
        log.info("job.completed", job_id=job.job_id, reels=len(job.reels))
        return job

    # ------------------------------------------------------------------ #
    def _process_generate(self, job: Job) -> Job:
        """Generate-from-scratch pipeline using the data-driven architecture.

        Steps: trend → script (ScenePlanner) → voiceover → scene_render → assemble → quality → publish.
        ZERO ffmpeg in this method. ZERO provider class imports. All via components + registry.
        """
        from reelforge.core.types import Scene, SceneClip, Caption, ReelManifest
        from reelforge.generate.scene_planner import ScenePlanner
        from reelforge.generate.scene_renderer import SceneRenderer
        from reelforge.generate.assembler import TimelineAssembler
        from reelforge.generate.story_loader import load_character, load_story_for_niche

        ctx = self._ctx(job)
        bind_job(tenant_id=job.tenant_id, job_id=job.job_id)
        trend = TrendReport.model_validate(job.trend_signals) if job.trend_signals else None
        script = Script.model_validate(job.script) if job.script else None
        scenes: list[Scene] = []
        scene_clips: list[SceneClip] = []
        captions: list[Caption] = [Caption.model_validate(c) for c in job.captions] if job.captions else []
        profile = (ChannelProfile.model_validate(job.channel_profile) if job.channel_profile
                   else self.profile_agent.read(ctx, job.channel_id))

        cursor = job.step_cursor.current_step
        remaining = (GENERATE_STEPS[GENERATE_STEPS.index(cursor):]
                     if cursor in GENERATE_STEPS else GENERATE_STEPS)

        for step in remaining:
            job.state = JobState(_state_for_generate(step))
            job.step_cursor.current_step = step
            self.job_store.upsert(job)
            log.info("job.step.start", step=step, job_id=job.job_id)
            try:
                if step == "trend_research":
                    trend = self.trend.run(ctx, job.generate_prefs.trend_topic or job.generate_prefs.niche, job.channel_id)
                    job.trend_signals = trend.model_dump(mode="json")

                elif step == "script":
                    # DATA-DRIVEN: load character + story template from YAML, plan scenes
                    char_name = job.generate_prefs.character_name
                    character = load_character(char_name) if char_name else None
                    template = load_story_for_niche(job.generate_prefs.niche or "comedy")
                    planner = ScenePlanner()
                    scenes, script = planner.plan(
                        template, character,
                        trend_signals=[t.model_dump() for t in (trend.trending_topics if trend else [])],
                        target_duration_ms=job.generate_prefs.target_duration_ms,
                    )
                    job.script = script.model_dump(mode="json")
                    job.story_template = template.name

                elif step == "voiceover":
                    # Build captions from scene dialogues (timing for the caption overlay)
                    if scenes:
                        offset_ms = 0
                        per_word_ms = 350
                        for scene in scenes:
                            words = scene.dialogue.split()
                            chunk_size = 3
                            for i in range(0, len(words), chunk_size):
                                chunk = words[i:i + chunk_size]
                                start = offset_ms + (i // chunk_size) * chunk_size * per_word_ms
                                end = start + len(chunk) * per_word_ms
                                captions.append(Caption(
                                    start_ms=start, end_ms=end, words=chunk,
                                    word_times=[[start + j * per_word_ms, start + (j + 1) * per_word_ms]
                                                for j in range(len(chunk))],
                                    style="word_karaoke", face_safe=True,
                                ))
                            offset_ms += int(scene.duration_s * 1000)
                        job.captions = [c.model_dump(mode="json") for c in captions]
                        job.voiceover_duration_ms = offset_ms

                elif step == "scene_render":
                    # Render each scene. In DryRun mode, use placeholder clips (no ffmpeg/providers).
                    if ctx.settings.providers.dryrun_all:
                        from reelforge.providers.dryrun import _placeholder_asset
                        for i, scene in enumerate(scenes):
                            ref = _placeholder_asset(
                                tenant_id=ctx.tenant_id, kind="video", mime="video/mp4",
                                name=f"dryrun_scene_{i}.mp4",
                                payload=b"\x00\x00\x00\x18ftyp" + scene.character_name.encode()[:48])
                            scene_clips.append(SceneClip(
                                scene_index=i, video_ref=ref.model_dump(mode="json"),
                                duration_s=scene.duration_s, status="rendered"))
                        log.info("scene_render.dryrun", scenes=len(scene_clips))
                    else:
                        renderer = SceneRenderer()
                        voice_id = job.generate_prefs.voice_id or ""
                        for i, scene in enumerate(scenes):
                            log.info("scene_render.start", scene=i, type=scene.scene_type.value,
                                     char=scene.character_name[:20])
                            clip = renderer.render(ctx, scene, voice_id=voice_id,
                                                   scene_visual=job.generate_prefs.scene_visual)
                            clip.scene_index = i
                            scene_clips.append(clip)
                    job.scene_clips = [c.model_dump(mode="json") for c in scene_clips]

                elif step == "assemble":
                    # In DryRun mode, produce a placeholder reel (no ffmpeg).
                    if ctx.settings.providers.dryrun_all:
                        from reelforge.providers.dryrun import _placeholder_asset
                        placeholder = _placeholder_asset(
                            tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                            name="dryrun_reel.mp4",
                            payload=b"\x00\x00\x00\x18ftyp" + b"dryrun-gen-reel")
                        manifest = ReelManifest(
                            source_job_id=ctx.job_id, sha256="dryrun",
                            duration_ms=int(sum(c.duration_s for c in scene_clips) * 1000),
                            width=1080, height=1920, captions=captions,
                            hook={"text": script.hook, "ms_range": [0, 2500]},
                            cta={"text": script.cta, "ms_range": [0, 0]},
                            language=script.language,
                        )
                        job.reels = [ReelRecord(
                            reel_id=manifest.reel_id, clip_id="generated",
                            asset_id=placeholder.asset_id, video_uri=placeholder.uri,
                            manifest=manifest.model_dump(mode="json"), score=0.0)]
                        log.info("assemble.dryrun", reel=placeholder.asset_id[:12])
                    else:
                        # TimelineAssembler: concat + xfade transitions + captions (ALL ffmpeg here)
                        assembler = TimelineAssembler()
                        reel_ref, manifest = assembler.assemble(
                            ctx, scene_clips, captions, script)
                        job.reels = [ReelRecord(
                            reel_id=manifest.reel_id, clip_id="generated",
                            asset_id=reel_ref.asset_id, video_uri=reel_ref.uri,
                            manifest=manifest.model_dump(mode="json"),
                            score=0.0, sha256=manifest.sha256)]

                elif step == "quality_check":
                    # QualityGuard: auto-detect issues + auto-fix
                    if job.reels:
                        try:
                            from reelforge.agents.quality_guard import QualityGuardAgent
                            rr = AssetRef(asset_id=job.reels[0].asset_id, tenant_id=job.tenant_id,
                                          kind="reel", mime="video/mp4")
                            qg = QualityGuardAgent()
                            qreport = qg.run(ctx, rr)
                            job.reels[0].manifest["quality_report"] = qreport
                            critical = [i for i in qreport.get("issues", [])
                                        if i.get("severity") == "critical"]
                            if critical:
                                log.warning("quality.critical", issues=[i["category"] for i in critical])
                        except Exception as e:  # noqa: BLE001
                            log.debug("quality.skip", error=str(e))

                elif step == "thumbnail":
                    for reel in job.reels:
                        rr = AssetRef(asset_id=reel.asset_id, tenant_id=job.tenant_id,
                                      kind="reel", mime="video/mp4")
                        thumb = self.thumbnail.run(ctx, rr, None)
                        reel.thumbnail_asset_id = thumb.asset_id

                elif step == "review":
                    decision = self.review.run(
                        ctx, [], auto_approve=job.prefs.auto_publish or self.settings.safety.dry_run)
                    if not decision.approved:
                        job.state = JobState.INPUT_REQUIRED
                        self.job_store.upsert(job)
                        log.info("job.paused_for_review", job_id=job.job_id)
                        return job

                elif step == "publish":
                    job.publish_state = self._publish_generate(ctx, job, script)

                job.step_cursor.completed_steps.append(step)
                job.step_cursor.last_step_task_id = new_id("tsk")
                self.job_store.upsert(job)
                log.info("job.step.done", step=step, job_id=job.job_id)
            except Exception as e:  # noqa: BLE001
                retriable = not isinstance(e, (PolicyError,))
                job.state = JobState.FAILED
                job.error = JobError(code=type(e).__name__, message=str(e), step=step, retriable=retriable)
                self.job_store.upsert(job)
                log.error("job.step.failed", step=step, job_id=job.job_id, error=str(e))
                raise

        job.state = JobState.COMPLETED
        self.job_store.upsert(job)
        log.info("generate_job.completed", job_id=job.job_id, reels=len(job.reels))
        return job

    # ------------------------------------------------------------------ #
    def _process_mood_mashup(self, job: Job) -> Job:
        """Mood mashup pipeline: music discovery → scene selection → beat-synced composition."""
        from reelforge.control.job import MOOD_MASHUP_STEPS
        from reelforge.core.types import TrackRef, SceneRef, BeatInfo, Script, Caption
        from reelforge.generate.mood_loader import load_mood

        ctx = self._ctx(job)
        bind_job(tenant_id=job.tenant_id, job_id=job.job_id)
        mood_config = load_mood(job.mood or "sad")
        track: TrackRef | None = None
        scene: SceneRef | None = None
        beat_info: BeatInfo | None = None
        captions: list[Caption] = []

        cursor = job.step_cursor.current_step
        remaining = (MOOD_MASHUP_STEPS[MOOD_MASHUP_STEPS.index(cursor):]
                     if cursor in MOOD_MASHUP_STEPS else MOOD_MASHUP_STEPS)

        for step in remaining:
            job.state = JobState(_state_for_mashup(step))
            job.step_cursor.current_step = step
            self.job_store.upsert(job)
            log.info("job.step.start", step=step, job_id=job.job_id)
            try:
                if step == "music_discover":
                    if ctx.settings.providers.dryrun_all:
                        track = TrackRef(name="Dry Run Song", artist="Test Artist",
                                         mood=job.mood, bpm=90, valence=0.2, energy=0.4)
                        log.info("mashup.music_dryrun", mood=job.mood)
                    else:
                        from reelforge.providers.music_lastfm import LastFmMusicProvider
                        provider = LastFmMusicProvider()
                        tracks = provider.discover(job.mood, limit=5)
                        track = tracks[0] if tracks else TrackRef(name="Fallback", mood=job.mood)
                    job.music_track = track.model_dump(mode="json")

                elif step == "scene_select":
                    # MOVIE RECAP MODE: if a local movie file is provided, analyze it
                    movie_path = job.generate_prefs.niche and None  # not used directly
                    # Check CreateMoodMashupRequest stored on the job
                    has_movie = bool(getattr(job, 'source_path', '') and job.source_path.startswith("mashup://") and job.mood)
                    # The movie_path is stored on the job's generate_prefs if set
                    if ctx.settings.providers.dryrun_all:
                        scene = SceneRef(movie_title="Dry Run Movie", rating=8.5,
                                         emotional_keywords=["test"], duration_s=30)
                        log.info("mashup.scene_dryrun")
                    else:
                        from reelforge.providers.movies_tmdb import TMDBMovieProvider
                        provider = TMDBMovieProvider()
                        scenes = provider.discover_scenes(job.mood, mood_config, limit=3)
                        scene = scenes[0] if scenes else SceneRef(movie_title="Fallback", rating=8.0)
                    job.movie_scene = scene.model_dump(mode="json")

                elif step == "beat_analyze":
                    if track and track.preview_url and not ctx.settings.providers.dryrun_all:
                        from reelforge.render.beat_sync import analyze_beats_from_url
                        beat_info = analyze_beats_from_url(track.preview_url)
                    else:
                        # No usable preview (Last.fm gives none): synthesize a tempo grid
                        # spanning the TARGET duration so cut_at_beats covers the full reel.
                        # The old 20-beat/9.5s fallback capped mashups at ~8s.
                        import math
                        bpm = float(getattr(track, "bpm", None) or 90)
                        target_s = (job.generate_prefs.target_duration_ms or 30000) / 1000.0
                        beat_step = 60.0 / bpm
                        n = max(8, int(math.ceil(target_s / beat_step)) + 1)
                        beat_info = BeatInfo(
                            tempo=bpm, beat_times=[round(beat_step * i, 3) for i in range(n)])
                    job.beat_info = beat_info.model_dump(mode="json")
                    # Build captions from mood examples
                    if mood_config:
                        offset = 0
                        for text in mood_config.caption_text_examples[:3]:
                            captions.append(Caption(start_ms=offset, end_ms=offset + 5000,
                                                    words=text.split(), style=mood_config.caption_style))
                            offset += 5000
                        job.captions = [c.model_dump(mode="json") for c in captions]

                elif step == "compose":
                    if ctx.settings.providers.dryrun_all:
                        from reelforge.providers.dryrun import _placeholder_asset
                        placeholder = _placeholder_asset(
                            tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                            name="dryrun_mashup.mp4",
                            payload=b"\x00\x00\x00\x18ftyp" + f"dryrun-mashup:{job.mood}".encode())
                        from reelforge.core.types import ReelManifest
                        manifest = ReelManifest(
                            source_job_id=ctx.job_id, sha256="dryrun",
                            duration_ms=job.generate_prefs.target_duration_ms,
                            width=1080, height=1920, captions=captions,
                            hook={"text": mood_config.caption_text_examples[0] if mood_config else "",
                                  "ms_range": [0, 3000]},
                            cta={"text": "Follow for more!", "ms_range": [0, 0]},
                            language="hi",
                        )
                        job.reels = [ReelRecord(
                            reel_id=manifest.reel_id, clip_id="mashup",
                            asset_id=placeholder.asset_id, video_uri=placeholder.uri,
                            manifest=manifest.model_dump(mode="json"), score=0.0)]
                    else:
                        from reelforge.generate.mood_mashup_assembler import MoodMashupAssembler
                        assembler = MoodMashupAssembler()
                        reel_ref, manifest = assembler.assemble(
                            ctx, scene, track, beat_info, mood_config, captions,
                            job.generate_prefs.target_duration_ms)
                        job.reels = [ReelRecord(
                            reel_id=manifest.reel_id, clip_id="mashup",
                            asset_id=reel_ref.asset_id, video_uri=reel_ref.uri,
                            manifest=manifest.model_dump(mode="json"),
                            score=0.0, sha256=manifest.sha256)]

                elif step == "quality_check":
                    if job.reels:
                        try:
                            from reelforge.agents.quality_guard import QualityGuardAgent
                            rr = AssetRef(asset_id=job.reels[0].asset_id, tenant_id=job.tenant_id,
                                          kind="reel", mime="video/mp4")
                            qreport = QualityGuardAgent().run(ctx, rr)
                            job.reels[0].manifest["quality_report"] = qreport
                        except Exception as e:  # noqa: BLE001
                            log.debug("quality.skip", error=str(e))

                elif step == "thumbnail":
                    for reel in job.reels:
                        rr = AssetRef(asset_id=reel.asset_id, tenant_id=job.tenant_id,
                                      kind="reel", mime="video/mp4")
                        thumb = self.thumbnail.run(ctx, rr, None)
                        reel.thumbnail_asset_id = thumb.asset_id

                elif step == "review":
                    decision = self.review.run(
                        ctx, [], auto_approve=job.prefs.auto_publish or self.settings.safety.dry_run)
                    if not decision.approved:
                        job.state = JobState.INPUT_REQUIRED
                        self.job_store.upsert(job)
                        return job

                elif step == "publish":
                    # Build a minimal Script for the publish step
                    pub_script = Script(
                        title=f"{track.name if track else ''} × {scene.movie_title if scene else ''}",
                        language="hi",
                        hook=mood_config.caption_text_examples[0] if mood_config else "",
                        cta="Follow for more!",
                        full_text=f"{track.name if track else ''} - {scene.movie_title if scene else ''}",
                        hashtags=["reels", "viral", job.mood, "mashup", "bollywood"],
                    )
                    job.publish_state = self._publish_generate(ctx, job, pub_script)

                job.step_cursor.completed_steps.append(step)
                job.step_cursor.last_step_task_id = new_id("tsk")
                self.job_store.upsert(job)
                log.info("job.step.done", step=step, job_id=job.job_id)
            except Exception as e:  # noqa: BLE001
                retriable = not isinstance(e, (PolicyError,))
                job.state = JobState.FAILED
                job.error = JobError(code=type(e).__name__, message=str(e), step=step, retriable=retriable)
                self.job_store.upsert(job)
                log.error("job.step.failed", step=step, job_id=job.job_id, error=str(e))
                raise

        job.state = JobState.COMPLETED
        self.job_store.upsert(job)
        log.info("mashup_job.completed", job_id=job.job_id, mood=job.mood, reels=len(job.reels))
        return job

    def _best_conns(self, tenant_id: str) -> dict:
        """One connection per platform, preferring ACTIVE+approved (else ACTIVE, else any).

        Tenants accumulate duplicate connections across re-auths; the old `{platform: c}`
        dict kept the *last* one, which could be a PENDING connection and silently route IG
        to the DryRunPublisher. This makes the choice deterministic and correct.
        """
        from reelforge.tenant.models import ConnStatus

        by_plat: dict[str, list] = {}
        for c in self.tenant_store.list_connections(tenant_id):
            by_plat.setdefault(c.platform, []).append(c)
        out = {}
        for plat, cs in by_plat.items():
            for pred in (
                lambda c: c.status == ConnStatus.ACTIVE and c.app_review_state == "approved",
                lambda c: c.status == ConnStatus.ACTIVE,
                lambda c: True,
            ):
                chosen = next((c for c in cs if pred(c)), None)
                if chosen:
                    out[plat] = chosen
                    break
        return out

    def _publish_generate(self, ctx: StepContext, job: Job, script: Script) -> list[PublishState]:
        from reelforge.publish.copywriting import fallback_copy, generate_copy
        from reelforge.providers.base import Capability

        states: list[PublishState] = []
        conns = self._best_conns(job.tenant_id)
        llm = ctx.registry.get(Capability.LLM)
        hook_txt = script.hook
        body_txt = script.full_text
        copy = generate_copy(llm, body=body_txt, hook=hook_txt) or fallback_copy(hook_txt, body_txt)
        for reel in job.reels:
            m = reel.manifest
            # Guard: never publish a placeholder/invalid reel in REAL mode. In dry-run the
            # DryRunPublisher is expected to handle stubs, so we don't block them there.
            if not ctx.settings.safety.dry_run:
                try:
                    size = ctx.assets.get_local(reel.asset_id, job.tenant_id).stat().st_size
                except Exception:  # noqa: BLE001
                    size = 0
                if size < 50_000:
                    log.error("publish.invalid_reel", asset=reel.asset_id[:12], size=size)
                    for platform in job.prefs.target_platforms:
                        states.append(PublishState(reel_id=reel.reel_id, platform=platform,
                                                   status="skipped", detail=f"invalid/placeholder reel ({size}B)"))
                    continue
            for platform in job.prefs.target_platforms:
                reel_ref = AssetRef(
                    asset_id=reel.asset_id, tenant_id=job.tenant_id, kind="reel", mime="video/mp4",
                    width=m.get("width", 1080), height=m.get("height", 1920),
                    duration_ms=m.get("duration_ms", 0),
                    uri=self._reel_uri(ctx, reel.asset_id, platform, job.tenant_id),
                )
                thumb_ref = (AssetRef(asset_id=reel.thumbnail_asset_id, tenant_id=job.tenant_id,
                            kind="thumb", mime="image/png") if reel.thumbnail_asset_id else None)
                conn = conns.get(platform)
                post = PublishRequest(
                    reel_ref=reel_ref, thumb_ref=thumb_ref,
                    snippet={"title": copy[0], "description": body_txt,
                             "tags": script.hashtags or copy[1]},
                    platform=platform, privacy=job.prefs.privacy, channel_id=job.channel_id,
                    bio_link=self._bio_link(ctx, job), hook=hook_txt, body=body_txt,
                )
                agent = self.pub_yt if platform == "youtube" else self.pub_ig
                review_state = conn.app_review_state if conn else "not_required"
                real = not ctx.settings.safety.dry_run
                if real:
                    from reelforge.publish.safety import SafetyGate
                    ok, reason = SafetyGate(ctx.settings).check(post, self.tenant_store, job.tenant_id)
                    if not ok:
                        log.warning("publish.safety_skip", platform=platform, reason=reason)
                        states.append(PublishState(reel_id=reel.reel_id, platform=platform,
                                                   status="skipped", detail=f"safety: {reason}"))
                        continue
                try:
                    result = agent.run(ctx, post, app_review_state=review_state)
                except Exception as e:  # noqa: BLE001
                    # One dead platform must never fail the whole job — record + continue
                    # so healthy platforms still publish (automation breaker stays calm).
                    log.error("publish.platform_failed", platform=platform, error=str(e)[:200])
                    states.append(PublishState(
                        reel_id=reel.reel_id, platform=platform, status="failed",
                        detail=str(e)[:200]))
                    continue
                states.append(PublishState(
                    reel_id=reel.reel_id, platform=platform, status=result.status,
                    external_id=result.external_id,
                    posted_at=result.posted_at.isoformat() if result.posted_at else None,
                    detail=result.detail))
        return states

    # ------------------------------------------------------------------ #
    def _publish(self, ctx: StepContext, job: Job, scored: list[ScoredClip]) -> list[PublishState]:
        from reelforge.publish.copywriting import fallback_copy, generate_copy
        from reelforge.providers.base import Capability

        states: list[PublishState] = []
        conns = self._best_conns(job.tenant_id)
        llm = ctx.registry.get(Capability.LLM)
        for reel in job.reels:
            sc = next((s for s in scored if s.clip_id == reel.clip_id), None)
            m = reel.manifest
            # LLM copywriting once per reel (title + hashtags); heuristic fallback.
            hook_txt = sc.candidate.hook_text if sc else ""
            body_txt = sc.candidate.body_text if sc else ""
            copy = generate_copy(llm, body=body_txt, hook=hook_txt) or fallback_copy(hook_txt, body_txt)
            for platform in job.prefs.target_platforms:
                reel_ref = AssetRef(
                    asset_id=reel.asset_id, tenant_id=job.tenant_id, kind="reel", mime="video/mp4",
                    width=m.get("width", 1080), height=m.get("height", 1920),
                    duration_ms=m.get("duration_ms", 0),
                    uri=self._reel_uri(ctx, reel.asset_id, platform, job.tenant_id),
                )
                thumb_ref = AssetRef(asset_id=reel.thumbnail_asset_id, tenant_id=job.tenant_id,
                                     kind="thumb", mime="image/png") if reel.thumbnail_asset_id else None
                conn = conns.get(platform)
                post = PublishRequest(
                    reel_ref=reel_ref, thumb_ref=thumb_ref,
                    snippet={"title": copy[0], "description": body_txt, "tags": copy[1]},
                    platform=platform, privacy=job.prefs.privacy,
                    channel_id=job.channel_id,
                    bio_link=self._bio_link(ctx, job),
                    hook=hook_txt, body=body_txt,
                )
                agent = self.pub_yt if platform == "youtube" else self.pub_ig
                review_state = conn.app_review_state if conn else "not_required"

                # Safety gate (real posts only): cadence / duplicate / min-gap / banned-text.
                real = not ctx.settings.safety.dry_run
                if real:
                    from reelforge.publish.safety import SafetyGate

                    ok, reason = SafetyGate(ctx.settings).check(post, self.tenant_store, job.tenant_id)
                    if not ok:
                        log.warning("publish.safety_skip", platform=platform, reason=reason)
                        states.append(PublishState(reel_id=reel.reel_id, platform=platform,
                                                   status="skipped", detail=f"safety: {reason}"))
                        continue

                try:
                    result = agent.run(ctx, post, app_review_state=review_state)
                except Exception as e:  # noqa: BLE001
                    # One dead platform must never fail the whole job — record + continue.
                    log.error("publish.platform_failed", platform=platform, error=str(e)[:200])
                    states.append(PublishState(
                        reel_id=reel.reel_id, platform=platform, status="failed",
                        detail=str(e)[:200]))
                    continue
                # Record successful real posts in the ledger (drives future cadence/dup checks).
                if real and result.status in ("published", "scheduled"):
                    self.tenant_store.record_post(
                        tenant_id=job.tenant_id, channel_id=job.channel_id, platform=platform,
                        reel_sha256=reel.asset_id, external_id=result.external_id,
                    )
                states.append(PublishState(
                    reel_id=reel.reel_id, platform=platform, status=result.status,
                    external_id=result.external_id, posted_at=result.posted_at.isoformat() if result.posted_at else None,
                    detail=result.detail,
                ))
        return states

    def _reel_uri(self, ctx: StepContext, asset_id: str, platform: str, tenant_id: str) -> str:
        # Instagram fetches server-side -> needs a public URL. YT reads the file we upload.
        if platform == "instagram":
            try:
                return ctx.assets.signed_url(asset_id, tenant_id=tenant_id, public=True)
            except Exception:  # noqa: BLE001
                return f"asset://{asset_id}"
        return f"asset://{asset_id}"

    def _bio_link(self, ctx: StepContext, job: Job) -> str:
        for ch in self.tenant_store.list_channels(job.tenant_id):
            if ch.platform == "instagram":
                return ch.bio_link
        return ""

    # ------------------------------------------------------------------ #
    def run_retention_learning(self, job_id: str):
        """Feedback loop: fetch retention (synthetic w/o OAuth) -> update + persist the
        channel profile so the next clip-discovery job is biased by what held viewers."""
        job = self.job_store.get(job_id)
        if not job:
            raise NonRetriableError(f"No such job: {job_id}")
        ctx = self._ctx(job)
        transcript = Transcript.model_validate(job.transcript) if job.transcript else Transcript(asset_id="")
        video_id = next((p.external_id for p in job.publish_state if p.external_id), job_id)
        snapshot = self.retention.run(
            ctx, video_id=video_id, channel_id=job.channel_id, transcript=transcript
        )
        profile = self.profile_agent.read(ctx, job.channel_id)
        profile = self.profile_agent.update(ctx, profile, snapshot)
        self.tenant_store.upsert_profile(profile)
        log.info("retention.learned", channel_id=job.channel_id, version=profile.version,
                 target_durations=profile.target_durations_ms, spikes=len(snapshot.spikes))
        return profile


def _build_prefs(req: "CreateJobRequest", dry: bool, settings: Settings):  # noqa: N807
    from reelforge.control.job import JobPrefs

    return JobPrefs(
        target_platforms=req.target_platforms or ["youtube", "instagram"],
        language=req.language, max_per_source=req.max_per_source,
        dry_run=dry, auto_publish=req.auto_publish,
    )



def _state_for(step: str) -> str:
    return {
        "ingest": "ingesting", "transcribe": "transcribing",
        "active_speaker": "tracking_speakers", "segment": "segmenting",
        "discover": "discovering", "score": "scoring", "select": "selecting",
        "review": "awaiting_review", "compose": "composing",
        "thumbnail": "thumbnailing", "publish": "publishing",
    }.get(step, "submitted")


def _state_for_generate(step: str) -> str:
    return {
        "trend_research": "researching", "script": "scripting", "voiceover": "voiceover",
        "scene_render": "avatar_gen", "assemble": "gen_composing", "quality_check": "validating",
        "review": "awaiting_review", "thumbnail": "thumbnailing", "publish": "publishing",
    }.get(step, "submitted")


def _state_for_mashup(step: str) -> str:
    return {
        "music_discover": "researching", "scene_select": "researching",
        "beat_analyze": "ingesting", "compose": "gen_composing",
        "quality_check": "validating", "review": "awaiting_review",
        "thumbnail": "thumbnailing", "publish": "publishing",
    }.get(step, "submitted")
