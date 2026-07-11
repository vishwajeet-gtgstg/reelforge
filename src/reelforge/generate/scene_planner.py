"""Scene planner: turns a StoryTemplate + Character + TrendReport into typed Scene objects.

This is where visual-story matching happens STRUCTURALLY: each scene's character_prompt
is built by combining the character's image_prompt with the scene's setting, so the Flux
image always matches what the dialogue describes.

Output: list[Scene] — typed, validated, ready for SceneRenderer.
"""

from __future__ import annotations

from typing import Any

from reelforge.core.logging import get_logger
from reelforge.core.types import Scene, SceneType, Script
from reelforge.generate.story_loader import CharacterDef, StoryTemplate, load_character

log = get_logger("reelforge.generate.scene_planner")


class ScenePlanner:
    """Plans typed Scenes from a StoryTemplate + Character + optional trend signals."""

    def plan(self, template: StoryTemplate, character: CharacterDef | None,
             trend_signals: list[dict] | None = None,
             target_duration_ms: int = 30000) -> tuple[list[Scene], Script]:
        """Returns (scenes, script) where script wraps the scenes for the Job."""
        char_name = character.display_name if character else "Character"
        char_img = character.image_prompt if character else f"photorealistic {char_name} character"

        scenes: list[Scene] = []
        all_dialogue: list[str] = []
        hook = ""

        for i, tmpl_scene in enumerate(template.scenes):
            scene_type = SceneType(tmpl_scene.get("type", "dialogue"))
            setting = tmpl_scene.get("setting", "")
            action = tmpl_scene.get("action", "standing, looking at camera")
            dialogue = tmpl_scene.get("dialogue_template", "Follow for more!").replace("{char}", char_name)
            duration_s = float(tmpl_scene.get("duration_s", 5))

            # Helper character for this scene (e.g., Doraemon appears in resolution)
            helper_name = tmpl_scene.get("helper_character")
            if helper_name:
                helper = load_character(helper_name)
                if helper:
                    scene_char_img = helper.image_prompt
                    scene_char_name = helper.display_name
                else:
                    scene_char_img = char_img
                    scene_char_name = char_name
            else:
                scene_char_img = char_img
                scene_char_name = char_name

            # Build the full Flux image prompt: character + setting
            character_prompt = f"{scene_char_img}, {setting}" if setting else scene_char_img

            # Build the motion prompt: action + cinematic quality hints
            motion_prompt = f"{scene_char_name} {action}, smooth cinematic camera movement, high quality"

            scene = Scene(
                scene_type=scene_type,
                character_name=scene_char_name,
                character_prompt=character_prompt,
                motion_prompt=motion_prompt,
                dialogue=dialogue,
                duration_s=duration_s,
            )
            scenes.append(scene)

            if i == 0:
                hook = dialogue
            all_dialogue.append(dialogue)

        full_text = " ".join(all_dialogue)
        cta = all_dialogue[-1] if all_dialogue else "Follow for more!"

        script = Script(
            title=hook[:60],
            language=template.language,
            niche=template.niche,
            hook=hook,
            body_sections=all_dialogue,
            cta=cta,
            full_text=full_text,
            target_duration_ms=target_duration_ms,
            shot_prompts=[s.motion_prompt for s in scenes],
            hashtags=["reels", "viral", char_name.lower(), template.niche.lower()],
            character_prompt=char_img,
            scene_prompt=scenes[0].motion_prompt if scenes else "",
            scenes=[s.model_dump(mode="json") for s in scenes],
        )

        log.info("scene_plan.done", scenes=len(scenes), template=template.name,
                 character=char_name, total_s=sum(s.duration_s for s in scenes))
        return scenes, script
