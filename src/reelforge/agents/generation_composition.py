"""Generation composition: avatar + B-roll + captions + hook/CTA -> a 9:16 reel.

REUSES render.render_reel (the same path as the repurpose pipeline). The visual base is the
avatar video when it's real; in DryRun (placeholder avatar) we synthesize a 9:16 test-pattern
base so G0 still emits a REAL captioned mp4 (no spend). Real avatar/B-roll/music land in G1-G3.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import Broll, Caption, ReelManifest, Script

REEL_W, REEL_H, REEL_FPS = 1080, 1920, 30
LUFS_TARGET = -14.0


class GenerationCompositionAgent(Agent):
    """Compose the generated reel: avatar base + captions + hook/CTA (render_reel)."""

    name = "generation_composition"
    skills = [{"id": "compose-generated-reel", "name": "Compose Generated Reel",
               "description": "Render a 9:16 reel from avatar + captions + B-roll."}]

    def run(self, ctx: StepContext, avatar_ref, broll_refs: list, captions: list[Caption],
            script: Script, music_ref=None):
        from reelforge.data.media import have_ffmpeg
        from reelforge.render import measure_lufs, render_reel

        dur = script.target_duration_ms or 45_000
        broll = [Broll(in_ms=0, out_ms=min(1500, dur), source="gen",
                       uri=getattr(r, "uri", "") or r.asset_id) for r in (broll_refs or [])[:1]]
        manifest = ReelManifest(
            source_job_id=ctx.job_id, sha256="dryrun", duration_ms=dur, fps=REEL_FPS,
            width=REEL_W, height=REEL_H, lufs=LUFS_TARGET, captions=captions, broll=broll,
            hook={"text": script.hook, "ms_range": [0, min(2500, dur)], "kind": "question"},
            cta={"text": script.cta, "ms_range": [max(0, dur - 2500), dur], "link_in_bio": False},
            reframes=[{"ms_range": [0, dur], "crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}],
            language=script.language,
            policy_checks=[{"name": "consent", "passed": True, "detail": "dry-run"}],
        )

        base = self._visual_base(ctx, avatar_ref, dur)
        if base is None:  # no ffmpeg -> placeholder reel (still completes, $0)
            reel_ref = ctx.assets.put_bytes(
                b"\x00\x00\x00\x18ftyp" + f"dryrun-gen-reel:{manifest.reel_id}".encode(),
                tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                original_name=f"{manifest.reel_id}.mp4")
            reel_ref.width, reel_ref.height, reel_ref.duration_ms = REEL_W, REEL_H, dur
            return reel_ref, manifest

        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        render_reel(source=base, clip_start_ms=0, clip_end_ms=dur,
                    manifest=manifest.model_dump(mode="json"),
                    reframe={"crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}, out_path=tmp.name)
        reel_ref = ctx.assets.put(
            tmp.name, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
            original_name=f"{manifest.reel_id}.mp4", duration_ms=dur, width=REEL_W, height=REEL_H, move=True)
        manifest.sha256 = reel_ref.asset_id
        manifest.lufs = measure_lufs(ctx.assets.get_local(reel_ref.asset_id, ctx.tenant_id))
        return reel_ref, manifest

    def _visual_base(self, ctx: StepContext, avatar_ref, duration_ms: int):
        """Return a real video path for the avatar, or synthesize a 9:16 test-pattern base."""
        from reelforge.data.media import probe_duration_ms

        path = ctx.assets.get_local(avatar_ref.asset_id, ctx.tenant_id)
        if (probe_duration_ms(path) or 0) > 500:  # real avatar video (G2+)
            return path
        if not shutil.which("ffmpeg"):  # dry-run avatar + no ffmpeg -> placeholder
            return None
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        secs = max(3.0, duration_ms / 1000.0)
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                 "-i", f"testsrc=size={REEL_W}x{REEL_H}:rate={REEL_FPS}",
                 "-t", f"{secs:.1f}", "-pix_fmt", "yuv420p", tmp.name],
                check=True, timeout=180,
            )
            return tmp.name
        except Exception:  # noqa: BLE001
            return None
