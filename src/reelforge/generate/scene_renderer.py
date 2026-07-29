"""Scene renderer: produces one SceneClip from one Scene.

Uses the provider REGISTRY (no direct provider imports, no bypass). Internally chains:
  1. ImageProvider (Flux) → character image
  2. VideoProvider (Wan/Kling/LTX) → animate the image
  3. TTSProvider (ElevenLabs/say) → synthesize the scene's dialogue
  4. AudioMuxer → mux VO onto the animated video

The mode (animated_character vs ken_burns vs talking_head) is determined by the
avatar_mode in GeneratePrefs and routed through the registry — the orchestrator
never imports provider classes directly.
"""

from __future__ import annotations

import os

from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef, Scene, SceneClip
from reelforge.generate.audio_muxer import mux_audio

log = get_logger("reelforge.generate.scene_renderer")

REEL_W, REEL_H = 1080, 1920


class SceneRenderer:
    """Renders a single Scene into a SceneClip (video + VO, synced)."""

    def render(self, ctx, scene: Scene, voice_id: str = "",
               scene_visual: str = "avatar") -> SceneClip:
        """Produce a synced video clip for one scene.

        scene_visual="avatar" (default): Flux image → avatar animation → VO → mux.
        scene_visual="video_gen": Seedance scene video (no avatar) → VO → mux.
        """
        from reelforge.providers.base import Capability

        if scene_visual == "video_gen":
            # Pure scene video: VIDEO_GEN (Seedance) renders the visual from the
            # scene's motion_prompt; the avatar/image path is skipped entirely.
            video_gen = ctx.registry.get(Capability.VIDEO_GEN)
            scene_video = video_gen.generate(scene.motion_prompt, duration_s=scene.duration_s)
        else:
            # Avatar path: Flux key frame → animate (becomes the scene video below).
            image_provider = ctx.registry.get(Capability.IMAGE_GEN)
            _char_image = image_provider.generate(scene.character_prompt)
            avatar_provider = ctx.registry.get(Capability.AVATAR)
            scene_video = avatar_provider.generate(
                scene.character_prompt,          # face_image_uri (overloaded: Flux prompt)
                scene.motion_prompt,             # audio_uri (overloaded: motion prompt)
                duration_s=scene.duration_s,
                aspect="9:16",
            )

        # TTS narration + mux (shared by both paths).
        tts = ctx.registry.get(Capability.TTS)
        vo_ref = tts.synthesize(scene.dialogue, voice_ref_uri=voice_id or None)
        vo_path = str(ctx.assets.get_local(vo_ref.asset_id, ctx.tenant_id))

        video_path = str(ctx.assets.get_local(scene_video.asset_id, ctx.tenant_id))
        synced_path = mux_audio(video_path, vo_path)

        synced_ref = ctx.assets.put(
            synced_path, tenant_id=ctx.tenant_id, kind="video", mime="video/mp4",
            original_name=f"scene_{scene.scene_type.value}.mp4", move=True)

        log.info("scene.rendered", type=scene.scene_type.value, visual=scene_visual,
                 char=scene.character_name[:20], asset=synced_ref.asset_id[:12])

        return SceneClip(
            scene_index=0,  # set by caller
            video_ref=synced_ref.model_dump(mode="json"),
            vo_ref=vo_ref.model_dump(mode="json"),
            duration_s=scene.duration_s,
            status="rendered",
        )
