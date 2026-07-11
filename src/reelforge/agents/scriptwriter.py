"""Scriptwriter agent: trend signals + channel profile -> a short-form Script.

Uses the LLMProvider (complete_json) when available; falls back to a heuristic script.
G-RETENTION: reads the channel's learned ChannelProfile (target_durations_ms,
avg_hook_len_ms — updated by the retention loop) and feeds them into the LLM prompt +
heuristic so scripts improve based on where viewers actually stayed/dropped.

Tone parameter (funny/educational/motivational/shocking) shapes the script style.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import ChannelProfile, Script, TrendReport

_SCHEMA = {
    "type": "object",
    "properties": {
        "hook": {"type": "string"}, "beats": {"type": "array", "items": {"type": "string"}},
        "cta": {"type": "string"}, "shot_prompts": {"type": "array", "items": {"type": "string"}},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["hook", "beats", "cta"],
}


class ScriptwriterAgent(Agent):
    """Turn trend signals into a punchy hook + body beats + CTA + shot directions."""

    name = "scriptwriter"
    skills = [{"id": "write-script", "name": "Write Script",
               "description": "Generate a short-form script from trends + retention data."}]

    def run(self, ctx: StepContext, trend: TrendReport, prefs, profile: ChannelProfile) -> Script:
        from reelforge.providers.base import Capability

        llm = ctx.registry.get(Capability.LLM)
        niche = trend.niche or getattr(prefs, "niche", "") or "your niche"
        language = getattr(prefs, "language", "en")
        tone = getattr(prefs, "tone", "engaging")
        character_name = getattr(prefs, "character_name", "")
        hook_seed = (trend.rising_hooks[0] if trend.rising_hooks else
                     f"The one thing about {niche} nobody tells you")

        # Retention-learned guidance from the channel profile.
        target_ms = (profile.target_durations_ms[1] if profile.target_durations_ms else 45000)
        hook_ms = profile.avg_hook_len_ms or 2500
        hook_words = max(4, int(hook_ms / 350))  # ~350ms/word spoken

        script = None
        if llm.meta.name != "dryrun":
            script = _llm_script(llm, niche, language, hook_seed, trend, tone, hook_words, target_ms)
        if script is None:
            script = _heuristic_script(niche, language, hook_seed, trend, tone, hook_words, target_ms,
                                        character_name=character_name)
        return script


def _llm_script(llm, niche, language, hook_seed, trend, tone, hook_words, target_ms) -> Script | None:
    lang_instruction = (
        "Write in HINGLISH (Hindi in Roman script — natural for Indian social media). "
        "Example: 'Paison ke baare mein yeh baat koi nahi batata.'"
    ) if language == "hi" else f"Write in {language}."

    try:
        d = llm.complete_json(
            f"You write viral {tone} short-form scripts. {lang_instruction} "
            f"Keep it punchy, curiosity-driven. "
            f"CHANNEL DATA: best-performing hooks are under {hook_words} words; "
            f"best total duration is {target_ms//1000}s. "
            f"Return ONLY JSON.",
            f"Niche: {niche}\nSeed hook idea: {hook_seed}\n"
            f"Trending formats: {', '.join(trend.trending_formats[:3])}\n"
            f"Tone: {tone}\n"
            f'JSON: {{"hook":"...","beats":["..."],"cta":"...","shot_prompts":["..."],"hashtags":["..."]}}',
            json_schema=_SCHEMA,
        )
    except Exception:  # noqa: BLE001
        return None
    beats = [str(b) for b in d.get("beats", [])][:5]
    if not beats:
        return None
    hook = str(d.get("hook", hook_seed))[:140]
    cta = str(d.get("cta", "Follow for more."))[:120]
    shots = [str(s) for s in d.get("shot_prompts", [])][:len(beats)] or [f"b-roll: {b[:40]}" for b in beats]
    tags = [str(t).lstrip("#").lower() for t in d.get("hashtags", [])][:8] or ["reels", "viral"]
    full = hook + " " + " ".join(beats) + " " + cta
    return Script(title=hook[:60], language=language, niche=niche, hook=hook, body_sections=beats,
                  cta=cta, full_text=full, target_duration_ms=target_ms, shot_prompts=shots, hashtags=tags)


def _heuristic_script(niche, language, hook_seed, trend, tone, hook_words, target_ms,
                      character_name="") -> Script:
    # Animated character mode — MULTI-SCENE story with multiple characters + strong motion
    if character_name and language == "hi":
        _DEFAULT_CHAR = "photorealistic character, realistic, expressive face, cinematic lighting, 8k photography"
        _CHAR_TEMPLATES = {
            "hulk": "photorealistic Incredible Hulk, cinematic movie-quality CGI, realistic skin texture, muscular green character, dramatic lighting, 8k photography",
            "doraemon": "photorealistic Doraemon robot cat character, movie CGI quality, realistic blue fur, expressive face, professional lighting",
            "samosa": "photorealistic talking samosa, real crispy golden samosa with cute expressive eyes, food photography quality, warm lighting",
            "plant": "photorealistic potted plant with a face, real green plant with expressive eyes, natural daylight, macro photography",
            "banana": "photorealistic talking banana character with a face, bright yellow, expressive eyes, kitchen counter, studio lighting",
            "robot": "photorealistic friendly robot character, sleek white and blue design, expressive LED eyes, modern setting, cinematic lighting",
        }
        char_prompt = _CHAR_TEMPLATES.get(character_name.lower(),
            f"photorealistic {character_name} character, realistic, expressive face, cinematic lighting, 8k")
        doraemon_prompt = _CHAR_TEMPLATES.get("doraemon", _DEFAULT_CHAR)
        samosa_prompt = _CHAR_TEMPLATES.get("samosa", _DEFAULT_CHAR)

        # 5-SCENE STORY ARC (~30s total): Hook → Setup → Conflict → Climax → Resolution
        # Each scene's IMAGE PROMPT matches its DIALOGUE (visual = story).
        # Narrative arc: entrance → discovery → problem → solution → celebration
        scenes = [
            {
                "character_prompt": f"{char_prompt}, standing outside a modern glass office building, looking up at the building with determination, city street background, morning light",
                "motion_prompt": f"{character_name.title()} walking towards the office building entrance confidently, pushing open the glass door, stepping inside, dynamic forward walking movement, camera follows from behind",
                "dialogue": f"Aaj {character_name.title()} ka pehla din hai is office mein. Dekhte hain kya hota hai!",
                "duration_s": 5.0,
            },
            {
                "character_prompt": f"{char_prompt}, standing in a bright modern open office space with rows of desks, multiple monitors and laptops visible, a few employees at their desks, large windows with city view, corporate environment",
                "motion_prompt": f"{character_name.title()} looking around the office with wide eyes and shocked expression, slowly turning head left and right taking in the scene, stepping forward cautiously, bewildered body language",
                "dialogue": f"Arre baap re! Itni saari computers aur sab itne seriously kaam kar rahe hain. {character_name.title()} ko toh dar lag raha hai!",
                "duration_s": 6.0,
            },
            {
                "character_prompt": f"{char_prompt}, sitting awkwardly at a small office desk in front of a tiny laptop, looking at the keyboard with confusion, scratching head, papers scattered on desk, fluorescent office lighting",
                "motion_prompt": f"{character_name.title()} sitting at desk staring at laptop screen, tentatively reaching for keyboard with one finger, looking confused at screen, tilting head sideways, awkward unsure movements",
                "dialogue": f"Yeh keyboard itni chhoti kyun hai? Ek ungli se type karun? {character_name.title()} se na ho payega yeh sab!",
                "duration_s": 6.0,
            },
            {
                "character_prompt": f"{doraemon_prompt}, appearing suddenly in the office next to {character_name.title()}, holding up a small glowing futuristic gadget with both hands, big excited smile, office background with desks",
                "motion_prompt": "Doraemon popping into frame from the right side energetically, holding up a glowing gadget with both hands above head, bouncing with excitement, showing it off proudly, dynamic joyful entrance",
                "dialogue": "Ruko ruko! Tension mat le! Mere paas ek aisa gadget hai jo tumhara saara kaam 5 second mein kar dega!",
                "duration_s": 6.0,
            },
            {
                "character_prompt": f"{char_prompt}, standing tall in the office with a huge joyful grin, both arms raised in victory, papers flying around, other office workers clapping in background, celebratory mood, warm golden lighting",
                "motion_prompt": f"{character_name.title()} jumping with joy, raising both fists in the air triumphantly, then turning to camera and giving a big enthusiastic thumbs up, confetti-like papers floating, victory celebration movement",
                "dialogue": f"Ek gadget ne poora kaam khatam! Ab toh roz aana padega is office mein. Follow karo for more!",
                "duration_s": 6.0,
            },
        ]

        hook = f"{character_name.title()} office aaya aur sab ho gaye paagal!"
        all_dialogue = " ".join(s["dialogue"] for s in scenes)
        cta = "Follow karo for more!"
        full = f"{hook} {all_dialogue} {cta}"

        return Script(
            title=hook[:60], language=language, niche=niche, hook=hook,
            body_sections=[s["dialogue"] for s in scenes],
            cta=cta, full_text=full, target_duration_ms=target_ms,
            shot_prompts=[s["motion_prompt"] for s in scenes],
            hashtags=["reels", "viral", character_name.lower(), "comedy", "hinglish"],
            character_prompt=char_prompt,
            scene_prompt=scenes[0]["motion_prompt"],
            scenes=scenes,
        )
    if character_name:  # English character mode
        hook = f"{character_name.title()} did THIS and everyone lost it!"
        beats = [
            f"{character_name.title()} faces a problem and reacts in the most unexpected way.",
            "Then something happens that changes everything — pure comedy.",
            "The ending is so good you'll want to save this and share it.",
        ]
        cta = "Follow for more character reels like this!"
        char_prompt = f"3D render of {character_name} character, expressive face, social media style"
        scene_prompt = f"{character_name} character moving and acting, comedy animation"
        full = f"{hook} " + " ".join(beats) + " " + cta
        return Script(
            title=hook[:60], language=language, niche=niche, hook=hook, body_sections=beats,
            cta=cta, full_text=full, target_duration_ms=target_ms,
            hashtags=["reels", "viral", character_name.lower()],
            character_prompt=char_prompt, scene_prompt=scene_prompt,
        )
    if language == "hi":
        # Hinglish — natural Indian creator tone. Not generic AI; specific, relatable, punchy.
        hooks_by_niche = {
            "finance": "Bhai, ₹500 mein mahina guzaarna hai? Ek trick hai mere paas...",
            "tech": "Yeh tech hack itna simple hai, tum gussa loge ki pehle kyun nahi pata tha.",
            "fitness": "30 din mein body transform karna hai? Sirf yeh ek cheez karo.",
            "food": "10 minute mein restaurant-style khana banana seekho, sach mein.",
        }
        n = niche.lower()
        hook = hooks_by_niche.get(n) or hooks_by_niche.get(
            next((k for k in hooks_by_niche if k in n), "finance"),
            "Bhai yeh ek cheez hai jo life badal degi, dhyan se sunna."
        )
        beats_by_tone = {
            "engaging": [
                "Dekho, sab log yeh galat karte hain — aur isse unka nuksaan hota hai.",
                "Asli trick yeh hai: simple lagta hai par 90% log ignore karte hain.",
                "Aaj se hi shuru karo, ek week mein farq khutub dikhega.",
            ],
            "funny": [
                "Pehle maine bhi yeh kiya aur meri halat dekh ke log haste the.",
                "Phir ek banda bola — 'bhai, galat kar raha hai tu!' aur life change ho gayi.",
                "Ab sab mera puchte hain 'kaise kiya?' — main bolta hoon, save kar lo yeh reel.",
            ],
            "motivational": [
                "Sun, abhi tum jahan ho wahan se aage jana hai. Aur yeh cheez tumhe wahan le jayegi.",
                "Log kehte hain 'time nahi hai' — time hai boss, bas priority nahi hai.",
                "Roz 5 minute do isko. Ek mahine baad khud bolna mujhe thank you.",
            ],
            "educational": [
                "Yeh fact sunke tumhara dimaag hil jayega — aur yeh 100% proven hai.",
                "Science kaise kaam karta hai isme, simple language mein samjhaata hoon.",
                "Agar yeh reel useful laga toh share karo — kisi ke kaam aayega.",
            ],
        }
        beats = beats_by_tone.get(tone, beats_by_tone["engaging"])
        cta = "Aise aur reels ke liye follow kar lo, promise worth it hoga."
    elif tone == "funny":
        beats = [
            f"Nobody told me this about {niche}, and it's hilarious.",
            "Here's what actually happens — and it's not what you think.",
            "Save this before it gets taken down.",
        ]
    elif tone == "motivational":
        beats = [
            f"This one principle changed how I approach {niche}.",
            "It's simple, but almost nobody does it consistently.",
            "Start today, and in 30 days you'll see the difference.",
        ]
    elif tone == "educational":
        beats = [
            f"Here's what most people get wrong about {niche}.",
            "The truth is simpler than you'd expect — and here's the proof.",
            "Apply this and you'll avoid the #1 mistake everyone makes.",
        ]
    else:
        beats = [
            f"Here's the part most people miss about {niche}.",
            "It comes down to one simple principle — and a quick example.",
            "Do this consistently and the results compound faster than you'd expect.",
        ]
    if language != "hi":
        cta = "Follow for one tip like this every day."
    shots = _visual_shots(niche, tone, beats)
    # Trim hook to learned word limit
    hook = hook_seed[:hook_words * 8] if len(hook_seed) > hook_words * 8 else hook_seed
    tags = ["reels", "viral", niche.split()[0].lower() if niche else "shorts"]
    full = f"{hook} " + " ".join(beats) + " " + cta
    return Script(title=hook[:60], language=language, niche=niche, hook=hook,
                  body_sections=beats, cta=cta, full_text=full, target_duration_ms=target_ms,
                  shot_prompts=shots, hashtags=tags)


def _visual_shots(niche: str, tone: str, beats: list[str]) -> list[str]:
    """Generate specific, visual B-roll prompts for each beat — not generic 'concept visual'."""
    n = niche.lower()
    if "finance" in n or "money" in n:
        return ["close-up of Indian rupee notes fanned on a wooden table, warm lighting",
                "screen recording of a savings app showing growing balance, green numbers",
                "person writing a budget plan in a notebook, pen circling a number"]
    elif "tech" in n or "ai" in n:
        return ["macro shot of a smartphone screen with AI chat interface, fingers typing",
                "circuit board close-up with glowing blue traces, cyberpunk aesthetic",
                "split screen: old bulky phone vs sleek modern phone side by side"]
    elif "fitness" in n or "health" in n:
        return ["dumbbells on a gym floor, dramatic side lighting, sweat droplets",
                "person doing push-ups, low angle, morning sun through window",
                "healthy meal prep: colorful vegetables in containers, top-down shot"]
    elif "food" in n or "cook" in n:
        return ["steam rising from a hot pan of Indian curry, close-up, golden hour",
                "hands chopping fresh vegetables on a wooden cutting board, fast motion",
                "finished dish plated beautifully, garnish being sprinkled, restaurant style"]
    else:
        # Generic but specific visual prompts per beat
        visuals = []
        for beat in beats:
            # Extract key words from the beat and make them visual
            key = beat.split(",")[0].split(".")[0][:40]
            visuals.append(f"cinematic shot illustrating: {key}, dramatic lighting, vertical composition")
        return visuals[:3] or ["cinematic establishing shot, dramatic sky, vertical composition"]
    tags = ["reels", "viral", niche.split()[0].lower() if niche else "shorts"]
    # Trim hook to learned word limit
    hook = hook_seed[:hook_words * 8] if len(hook_seed) > hook_words * 8 else hook_seed
    full = f"{hook} " + " ".join(beats) + " " + cta
    return Script(title=hook[:60], language=language, niche=niche, hook=hook,
                  body_sections=beats, cta=cta, full_text=full, target_duration_ms=target_ms,
                  shot_prompts=shots, hashtags=tags)
