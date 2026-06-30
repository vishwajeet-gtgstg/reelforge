"""Reel composition agent: render a 9:16 reel + manifest.

Phase 0 (dry-run): builds the full ReelManifest (captions from word timestamps,
hook/cta ranges, reframe crop from active-speaker hints, LUFS target) and
materialises a PLACEHOLDER reel asset. Phase 4 swaps in the real ffmpeg render
(reframe -> captions -> B-roll -> hook/CTA cards -> single H.264 encode at -14 LUFS)
using this exact manifest.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import Broll, Caption, ReelManifest
from reelforge.providers.base import Capability

REEL_W, REEL_H, REEL_FPS = 1080, 1920, 30
LUFS_TARGET = -14.0


class ReelCompositionAgent(Agent):
    """Compose a 9:16 reel: reframe, captions, B-roll, hook, CTA, normalize audio."""

    name = "reel_composition"
    skills = [{"id": "compose-reel", "name": "Compose Reel", "description": "Render a 9:16 reel with captions/B-roll/hook/CTA."}]

    def run(self, ctx: StepContext, scored, normalized, transcript, tracks) -> tuple[object, ReelManifest]:
        clip = scored.candidate
        dur = max(1, clip.end_ms - clip.start_ms)

        captions: list[Caption] = []
        for seg in transcript.segments:
            if seg.end_ms < clip.start_ms or seg.start_ms > clip.end_ms:
                continue
            ws = seg.words or []
            captions.append(Caption(
                start_ms=max(0, seg.start_ms - clip.start_ms),
                end_ms=max(0, seg.end_ms - clip.start_ms),
                words=[w.text for w in ws] or seg.text.split(),
                word_times=[[max(0, w.start_ms - clip.start_ms),
                             max(0, w.end_ms - clip.start_ms)] for w in ws] or None,
                style="word_karaoke", face_safe=True,
            ))

        # B-roll from image gen at the clip's emphatic point (placeholder in dry-run).
        broll = [Broll(in_ms=0, out_ms=min(1500, dur), source="gen",
                       uri=ctx.registry.get(Capability.IMAGE_GEN).generate(clip.body_text[:80]).uri)]

        reframe = {}
        if tracks and tracks.tracks:
            h = tracks.tracks[0].reframe_hint
            reframe = {"crop_x": h.crop_x, "crop_y": h.crop_y, "scale": h.scale}

        manifest = ReelManifest(
            source_job_id=ctx.job_id, sha256="dryrun", duration_ms=dur,
            fps=REEL_FPS, width=REEL_W, height=REEL_H, lufs=LUFS_TARGET,
            captions=captions, broll=broll,
            hook={"text": clip.hook_text, "ms_range": [0, min(2500, dur)], "kind": "question"},
            cta={"text": clip.cta_text, "ms_range": [max(0, dur - 2500), dur], "link_in_bio": False},
            reframes=[{"ms_range": [0, dur], **reframe}],
            language=(transcript.detected_langs or ["en"])[0],
            policy_checks=[{"name": "copyright_audio", "passed": True, "detail": "dry-run"}],
        )

        # Materialise the reel: REAL ffmpeg render unless we're in dryrun_all (CI/offline)
        # or ffmpeg is absent — then fall back to a placeholder so the pipeline never breaks.
        from reelforge.data.media import have_ffmpeg

        real = (not ctx.settings.providers.dryrun_all) and have_ffmpeg()
        if real:
            import tempfile

            from reelforge.render import measure_lufs, render_reel

            src = ctx.assets.get_local(normalized.asset_id, ctx.tenant_id)
            tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
            tmp.close()
            render_reel(
                source=src, clip_start_ms=clip.start_ms, clip_end_ms=clip.end_ms,
                manifest=manifest.model_dump(mode="json"), reframe=reframe, out_path=tmp.name,
            )
            reel_ref = ctx.assets.put(
                tmp.name, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                original_name=f"{manifest.reel_id}.mp4", duration_ms=dur,
                width=REEL_W, height=REEL_H, move=True,
            )
            manifest.sha256 = reel_ref.asset_id  # asset_id == sha256 (content-addressed)
            manifest.lufs = measure_lufs(ctx.assets.get_local(reel_ref.asset_id, ctx.tenant_id))
        else:
            reel_ref = ctx.assets.put_bytes(
                b"\x00\x00\x00\x18ftyp" + f"dryrun-reel:{clip.clip_id}".encode(),
                tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                original_name=f"{manifest.reel_id}.mp4",
            )
            reel_ref.width, reel_ref.height, reel_ref.duration_ms = REEL_W, REEL_H, dur
        return reel_ref, manifest
