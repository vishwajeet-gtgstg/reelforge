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
    def process(self, job: Job) -> Job:
        """Run steps from the cursor to completion (or a pause), by job kind."""
        if job.kind == JobKind.GENERATE:
            return self._process_generate(job)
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
        """Generate-from-scratch pipeline: trend -> script -> voice -> avatar -> reel."""
        ctx = self._ctx(job)
        bind_job(tenant_id=job.tenant_id, job_id=job.job_id)
        trend = TrendReport.model_validate(job.trend_signals) if job.trend_signals else None
        script = Script.model_validate(job.script) if job.script else None
        voiceover = AssetRef.model_validate(job.voiceover_ref) if job.voiceover_ref else None
        avatar_ref = AssetRef.model_validate(job.avatar_ref) if job.avatar_ref else None
        broll_refs = [AssetRef.model_validate(b) for b in job.broll_refs]
        captions: list = []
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
                    trend = self.trend.run(ctx, job.generate_prefs.niche, job.channel_id)
                    job.trend_signals = trend.model_dump(mode="json")
                elif step == "script":
                    script = self.scriptwriter.run(ctx, trend or TrendReport(niche=job.generate_prefs.niche),
                                                   job.generate_prefs, profile)
                    script.target_duration_ms = job.generate_prefs.target_duration_ms
                    job.script = script.model_dump(mode="json")
                elif step == "voiceover":
                    # Multi-scene mode: generate a SEPARATE voice clip per scene's dialogue
                    # so audio matches what's on screen (Hulk talks during Hulk's scene, etc.)
                    scenes_data = (script.get("scenes") if isinstance(script, dict)
                                   else getattr(script, "scenes", [])) or []
                    if scenes_data and len(scenes_data) > 1:
                        from reelforge.providers.base import Capability
                        tts = ctx.registry.get(Capability.TTS)
                        voice_id = job.generate_prefs.voice_id or None
                        scene_vo_refs = []
                        scene_captions = []
                        scene_offset_ms = 0
                        for i, scene in enumerate(scenes_data):
                            dialogue = scene.get("dialogue", "")
                            vo_ref = tts.synthesize(dialogue, voice_ref_uri=voice_id)
                            scene_vo_refs.append(vo_ref)
                            # Build captions timed relative to this scene's start within the full reel
                            scene_caps = _scene_captions(dialogue, scene_offset_ms)
                            scene_captions.extend(scene_caps)
                            from reelforge.data.media import probe_duration_ms
                            vo_dur = probe_duration_ms(ctx.assets.get_local(vo_ref.asset_id, ctx.tenant_id)) or 4000
                            scene_offset_ms += vo_dur
                        # Store the per-scene VO refs; the main voiceover is the concatenation
                        job.voiceover_ref = scene_vo_refs[0].model_dump(mode="json")
                        job.broll_refs = [v.model_dump(mode="json") for v in scene_vo_refs]
                        voiceover = scene_vo_refs[0]
                        captions = scene_captions
                        job.voiceover_duration_ms = scene_offset_ms
                    else:
                        voiceover, captions = self.voiceover.run(
                            ctx, script, voice_ref_uri=job.generate_prefs.voice_id or None)
                        job.voiceover_ref = voiceover.model_dump(mode="json")
                        job.voiceover_duration_ms = script.target_duration_ms
                elif step == "avatar":
                    if job.generate_prefs.avatar_mode == "ken_burns":
                        # Ken Burns: Flux photorealistic image + ffmpeg zoom (always sharp, no artifacts)
                        import os
                        char_prompt = (script.get("character_prompt") if isinstance(script, dict)
                                       else getattr(script, "character_prompt", "")) or "character"
                        if os.environ.get("FAL_KEY"):
                            from reelforge.providers.gen.avatar_ken_burns import KenBurnsAvatar
                            kb = KenBurnsAvatar(tenant_id=job.tenant_id)
                            avatar_ref = kb.generate(char_prompt, "",
                                                     duration_s=job.voiceover_duration_ms / 1000)
                        else:
                            from reelforge.providers.dryrun import DryRunAvatar
                            avatar_ref = DryRunAvatar(tenant_id=job.tenant_id).generate(char_prompt, "")
                    elif job.generate_prefs.avatar_mode == "animated_character":
                        # Multi-scene: each scene = Flux image → Wan motion → mux scene VO onto clip
                        import os
                        scenes_data = (script.get("scenes") if isinstance(script, dict)
                                  else getattr(script, "scenes", [])) or []
                        # Per-scene voiceover refs (stored in broll_refs from voiceover step)
                        scene_vo_refs = ([AssetRef.model_validate(b) for b in job.broll_refs]
                                         if job.broll_refs else [])
                        if os.environ.get("FAL_KEY") and scenes_data:
                            from reelforge.providers.gen.avatar_character_ltx import CharacterLtxAvatar
                            char_provider = CharacterLtxAvatar(tenant_id=job.tenant_id)
                            scene_clips = []
                            for i, scene in enumerate(scenes_data):
                                log.info("avatar.scene_start", scene=i,
                                         character=scene.get("character_prompt","")[:40])
                                # Generate the video clip
                                clip = char_provider.generate(
                                    scene["character_prompt"],
                                    scene["motion_prompt"],
                                    duration_s=scene.get("duration_s", 6.0))
                                # MUX this scene's voiceover onto the video clip BEFORE concat
                                # so audio is synced to what's on screen
                                if scene_vo_refs and i < len(scene_vo_refs):
                                    clip = _mux_scene_audio(ctx, clip, scene_vo_refs[i], job.tenant_id)
                                scene_clips.append(clip)
                            job.broll_refs = [c.model_dump(mode="json") for c in scene_clips]
                            avatar_ref = scene_clips[0]
                        elif os.environ.get("FAL_KEY"):
                            # Single-scene fallback
                            from reelforge.providers.gen.avatar_character_ltx import CharacterLtxAvatar
                            char_provider = CharacterLtxAvatar(tenant_id=job.tenant_id)
                            char_prompt = (script.get("character_prompt") if isinstance(script, dict)
                                           else getattr(script, "character_prompt", "")) or "character"
                            scene_prompt = (script.get("scene_prompt") if isinstance(script, dict)
                                            else getattr(script, "scene_prompt", "")) or "character speaking"
                            avatar_ref = char_provider.generate(
                                char_prompt, scene_prompt,
                                duration_s=job.voiceover_duration_ms / 1000)
                        else:
                            from reelforge.providers.dryrun import DryRunAvatar
                            avatar_ref = DryRunAvatar(tenant_id=job.tenant_id).generate("character", "speaking")
                    else:
                        face = job.generate_prefs.avatar_face_asset_id or ""
                        audio_uri = (voiceover.uri if voiceover and voiceover.uri
                                     else f"asset://{voiceover.asset_id}" if voiceover else "")
                        avatar_ref = self.avatar.run(
                            ctx, face, audio_uri,
                            duration_s=job.voiceover_duration_ms / 1000,
                            niche=job.generate_prefs.niche,
                            gender=job.generate_prefs.avatar_gender)
                    job.avatar_ref = avatar_ref.model_dump(mode="json")
                elif step == "broll":
                    # If multi-scene avatar already set broll_refs to scene clips, keep them.
                    if job.broll_refs and len(job.broll_refs) > 1:
                        broll_refs = [AssetRef.model_validate(b) for b in job.broll_refs]
                    else:
                        broll_refs = self.broll.run(ctx, script.shot_prompts, script.target_duration_ms)
                        job.broll_refs = [b.model_dump(mode="json") for b in broll_refs]
                elif step == "generate_compose":
                    reel_ref, manifest = self.gen_compose.run(
                        ctx, avatar_ref, broll_refs, captions, script,
                        voiceover_ref=voiceover)
                    job.reels = [ReelRecord(
                        reel_id=manifest.reel_id, clip_id="generated", asset_id=reel_ref.asset_id,
                        video_uri=reel_ref.uri, manifest=manifest.model_dump(mode="json"),
                        score=0.0, sha256=manifest.sha256)]
                    # Automated quality guard: check the rendered reel for issues
                    # (caption overlap, blur, saturation, dark frames). Catches problems
                    # BEFORE showing the user, so they don't have to spot them.
                    try:
                        from reelforge.agents.quality_guard import QualityGuardAgent
                        qg = QualityGuardAgent()
                        qreport = qg.run(ctx, reel_ref)
                        job.reels[0].manifest["quality_report"] = qreport
                        critical = [i for i in qreport.get("issues", []) if i.get("severity") == "critical"]
                        if critical:
                            log.warning("quality.critical_issues", reel_id=reel_ref.asset_id[:12],
                                        issues=[i["category"] for i in critical])
                    except Exception as e:  # noqa: BLE001  (quality guard is advisory, not blocking)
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

    def _publish_generate(self, ctx: StepContext, job: Job, script: Script) -> list[PublishState]:
        from reelforge.publish.copywriting import fallback_copy, generate_copy
        from reelforge.providers.base import Capability

        states: list[PublishState] = []
        conns = {c.platform: c for c in self.tenant_store.list_connections(job.tenant_id)}
        llm = ctx.registry.get(Capability.LLM)
        hook_txt = script.hook
        body_txt = script.full_text
        copy = generate_copy(llm, body=body_txt, hook=hook_txt) or fallback_copy(hook_txt, body_txt)
        for reel in job.reels:
            m = reel.manifest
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
                result = agent.run(ctx, post, app_review_state=review_state)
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
        conns = {c.platform: c for c in self.tenant_store.list_connections(job.tenant_id)}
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

                result = agent.run(ctx, post, app_review_state=review_state)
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


def _scene_captions(dialogue: str, offset_ms: int) -> list:
    """Build word-level captions for a scene's dialogue, offset by the scene's start time."""
    from reelforge.core.types import Caption
    words = dialogue.split()
    if not words:
        return []
    # Estimate ~350ms per word for timing
    per_word_ms = 350
    captions = []
    for i, word in enumerate(words[:6]):  # max 6 words shown as one caption block
        pass  # individual words handled by single-word rendering
    # One caption per ~3 words for readability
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
    return captions


def _mux_scene_audio(ctx, video_ref, vo_ref, tenant_id: str):
    """Mux a scene's voiceover onto its video clip. Audio plays fully (no cutoff).
    If VO > video: loop the last frame of video to match audio (freeze-frame extension).
    If VO < video: pad audio with silence to match video."""
    import subprocess
    import tempfile

    video_path = str(ctx.assets.get_local(video_ref.asset_id, tenant_id))
    vo_path = str(ctx.assets.get_local(vo_ref.asset_id, tenant_id))

    # Probe durations
    def _dur(path):
        try:
            return float(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", path], timeout=10).decode().strip())
        except Exception:
            return 0.0
    v_dur = _dur(video_path)
    a_dur = _dur(vo_path)

    tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    tmp.close()
    try:
        if a_dur > v_dur and v_dur > 0.5:
            # VO is LONGER than video → extend video by freezing last frame
            # Split: original video + frozen last frame for the extra duration
            extra = a_dur - v_dur + 0.3  # small buffer
            ext_path = tmp.name + "_ext.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-i", video_path, "-i", vo_path,
                 "-filter_complex",
                 f"[0:v]tpad=stop_mode=clone:stop_duration={extra}[vpad];"
                 f"[1:a]loudnorm=I=-14:TP=-1:LRA=11[a]",
                 "-map", "[vpad]", "-map", "[a]",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                 "-c:a", "aac", "-b:a", "128k",
                 "-shortest", tmp.name],
                check=True, timeout=120)
        else:
            # VO is shorter or equal → pad audio with silence to match video
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-i", video_path, "-i", vo_path,
                 "-filter_complex",
                 "[1:a]apad,loudnorm=I=-14:TP=-1:LRA=11[a]",
                 "-map", "0:v", "-map", "[a]",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                 "-c:a", "aac", "-b:a", "128k",
                 "-shortest", tmp.name],
                check=True, timeout=120)
        return ctx.assets.put(tmp.name, tenant_id=tenant_id, kind="video", mime="video/mp4",
                              original_name=f"scene_synced.mp4", move=True)
    except Exception:  # noqa: BLE001
        return video_ref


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
        "avatar": "avatar_gen", "broll": "broll_gen", "generate_compose": "gen_composing",
        "review": "awaiting_review", "thumbnail": "thumbnailing", "publish": "publishing",
    }.get(step, "submitted")
