"""Thumbnail agent: produce a thumbnail for the reel.

Real path (not dryrun_all + ffmpeg): extract a 9:16 PNG frame from the rendered reel
at the hook moment. Flux-generated subject-locked thumbnails are Phase 8 (diffusion,
GPU-leaning) — this gives a real, usable thumbnail now with no heavy model.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.providers.base import Capability


class ThumbnailAgent(Agent):
    """Make a thumbnail (real frame now; Flux variants = Phase 8)."""

    name = "thumbnail"
    skills = [{"id": "make-thumbnail", "name": "Make Thumbnail", "description": "Generate/select a thumbnail with variants."}]

    def run(self, ctx: StepContext, reel_ref, scored):
        from reelforge.data.media import have_ffmpeg

        real = (not ctx.settings.providers.dryrun_all) and have_ffmpeg() and reel_ref is not None
        if real:
            import tempfile

            from reelforge.render import make_thumbnail

            reel_path = ctx.assets.get_local(reel_ref.asset_id, ctx.tenant_id)
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            tmp.close()
            make_thumbnail(reel_path=reel_path, out_path=tmp.name, at_s=1.0)
            return ctx.assets.put(
                tmp.name, tenant_id=ctx.tenant_id, kind="thumb", mime="image/png",
                original_name="thumb.png", move=True,
            )
        # Fallback: image_gen provider (DryRun placeholder in dryrun_all).
        img = ctx.registry.get(Capability.IMAGE_GEN)
        hook = (scored.candidate.hook_text if scored and scored.candidate else "reel")
        prompt = f"Bold click-worthy thumbnail: {hook[:80]}"
        return img.generate(prompt)
