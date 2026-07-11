# CLAUDE.md — AI Operating Manual for ReelForge

> **This file is auto-read by Claude Code in every context.** It is the AI's instruction manual.
> For the full map, read `AGENTS.md`. For status, read `BUILD_BOARD.md`.

## What is ReelForge?

ReelForge is an **A2A-protocol multi-agent engine** that creates and publishes viral short-form video content. Three pipelines:
1. **Repurpose**: long video → clips → captioned reels → YouTube + Instagram
2. **Generate**: trend → script → AI avatar → Hinglish reel → publish
3. **Mood Mashup**: trending song + emotional movie scene → beat-synced reel → publish

## Quick Start
```bash
cd ~/reelforge
uv sync --extra dev
uv run pytest -q                    # run tests (MUST pass before commit)
uv run reelforge bootstrap --self   # seed account
REELFORGE_PROFILE=local uv run reelforge job create --source <video> --dry-run
```

## Where things are
| Want | Go |
|---|---|
| Full architecture map | `AGENTS.md` |
| What's done / next | `BUILD_BOARD.md` |
| One component's spec | `docs/components/{agents,providers,subsystems}/` |
| Data contracts (JSON schemas) | `docs/contracts/` |
| Ops recipes | `docs/runbooks/` |
| Config (edit `local.toml` ONLY) | `config/` |
| Story templates (YAML, no Python) | `data/stories/` |
| Character definitions (YAML) | `data/characters/` |
| Mood definitions (YAML) | `data/moods/` |

## CRITICAL: What NOT to do (invariants)
1. **Never edit `config/base.toml` or `config/dryrun.toml`** — edit `config/local.toml` only
2. **Never inline media in A2A Parts** (>256 KiB → FilePart{uri})
3. **Never load non-commercial weights** (pyannote-3.1, XTTS-v2, F5-TTS, Flux-dev) — registry blocks these
4. **Never make real API calls in tests** — conftest sets `REELFORGE_NO_DOTENV=1` and `REELFORGE_PROFILE=dryrun`
5. **Never add >200-line functions** — extract into separate components
6. **Never hardcode story/character/mood content in Python** — use `data/` YAML files
7. **Never import provider classes directly in the orchestrator** — use `ctx.registry.get(Capability.X)`
8. **Never run ffmpeg/subprocess in the orchestrator** — all ffmpeg in `generate/` or `render/`
9. **Never commit secrets** — `.env`, `client_secret*.json`, `*.mp4` are gitignored
10. **Never bypass the provider registry** — `@provider` decorator + `config/local.toml` flip is the ONLY way to add a provider

## CRITICAL: What to ALWAYS do
1. **Run `uv run pytest -q` before committing** — all tests must pass
2. **Update `BUILD_BOARD.md`** after completing any phase or component
3. **Write a component spec** in `docs/components/` for every new file
4. **Add new providers to `_register_real()`** in `src/reelforge/providers/registry.py`
5. **Use the `reelforge:resume` skill** when cold-starting in a new session
6. **Keep functions under 200 lines** — if longer, extract a component
7. **Use type hints** on all public functions
8. **Keep DryRun as the default** — `dryrun_all=true` in `config/base.toml`; flip in `local.toml` only

## How to add things (quick reference)

### New provider (plug-and-play)
```python
# 1. Create: src/reelforge/providers/<name>.py
@provider(ProviderMeta(name="my_provider", capability=Capability.X,
                       license=License.MIT, tier=Tier.LOCAL))
class MyProvider:
    def do_thing(self, ...): ...

# 2. Register: add to _register_real() in registry.py
# 3. Flip config: config/local.toml → providers.<cap> = "my_provider"
# 4. Spec: docs/components/providers/<cap>.md
# 5. Test: must pass with DryRun fallback
```

### New agent
```python
# 1. Create: src/reelforge/agents/<name>.py
class MyAgent(Agent):
    name = "my_agent"
    skills = [{"id": "do-thing", "name": "Do Thing", "description": "..."}]
    def run(self, ctx, ...): ...

# 2. Register: add to AGENTS dict in agents/__init__.py
# 3. Wire: add step to GENERATE_STEPS or STEPS in control/job.py + handler in orchestrator
# 4. Spec: docs/components/agents/<name>.md
```

### New character (zero Python)
```yaml
# data/characters/my_char.yaml
name: my_char
display_name: My Character
image_prompt: "photorealistic character description..."
voice_id: ""
gender: male
traits: [funny, smart]
settings: [office, home]
```

### New story template (zero Python)
```yaml
# data/stories/my_story.yaml
name: my_story
display_name: "My Story"
niche: comedy
language: hi
scenes:
  - type: entrance
    setting: "scene description"
    action: "character action"
    dialogue_template: "{char} says something..."
    duration_s: 5
```

### New mood (zero Python)
```yaml
# data/moods/my_mood.yaml
name: my_mood
display_name: "My Mood"
spotify_keywords: ["mood songs"]
audio_features: {valence_min: 0.3, valence_max: 0.7}
tmdb_genres: [18]
color_grade: {saturation: 1.0, temperature: "warm"}
```

## Architecture layers (do not cross)
```
core/       → types, config, errors, ids (shared, no deps)
data/       → asset store (content-addressed, local/S3)
providers/  → @provider + registry (plug-and-play, license-gated)
agents/     → stateless executors (orchestrator calls via registry, not direct imports)
control/    → orchestrator (thin coordinator — NO ffmpeg, NO provider imports)
generate/   → story engine, scene planner, assembler (ALL ffmpeg isolated here)
render/     → ffmpeg rendering, beat sync, text overlay (ALL ffmpeg isolated here)
publish/    → YouTube, Instagram, IG insights, OAuth
cli/        → typer commands
```

## Test conventions
- Unit tests: `tests/unit/` — no network, no models, fast (<1s each)
- Integration tests: `tests/integration/` — may use DryRun providers, no real API calls
- Golden samples: `tests/golden/` — committed expected outputs
- conftest.py: sets `REELFORGE_NO_DOTENV=1`, `REELFORGE_PROFILE=dryrun`, isolated tmp paths per test

## LLM providers
- **Ollama** (default, local, free): `ollama serve &` → `ollama pull qwen2.5:7b`
- **Groq** (free hosted): set `REELFORGE__PROVIDERS__LLM__BASE_URL/API_KEY/MODEL` in `.env`
- Both use the OpenAI-compatible `LLMProvider` Protocol — swap via config
- Graceful fallback: if LLM unreachable, agents use heuristic (no crash)

## Environment
- Apple M3 / 16GB / no GPU — all models run CPU/MPS, never load >2GB models simultaneously
- Python 3.14 via uv
- ffmpeg 8 (no libass/drawtext — captions via Pillow PNG overlays)
- Config: `REELFORGE_PROFILE=local` for real, `=dryrun` for safe
