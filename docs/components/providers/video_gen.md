# VIDEO_GEN — Seedance (ByteDance, via fal)

**Capability:** `VIDEO_GEN` — text/image → short video clip.
**Provider:** `seedance` · **License:** MIT · **Tier:** PAID · **opt-in** (`generate.allow_paid`).
**File:** `src/reelforge/providers/gen/video_gen_seedance.py`

## What it does
Pure-scene video generation for the **Generate** pipeline. Given a visual prompt
(and optional key-frame image), returns a 9:16 mp4 clip. Used by `SceneRenderer`'s
`scene_video` mode (`scene_visual="video_gen"`) for original reels: Seedance renders
the scene, TTS narrates the dialogue, `mux_audio` joins them — no talking-head avatar.

## Endpoint (fal)
- t2v: `fal-ai/bytedance/seedance/v1/pro/text-to-video` (default)
- i2v: `fal-ai/bytedance/seedance/v1/pro/image-to-video` (when `image_url` given)

Override via env to swap models (e.g. a future "2.0"):
`REELFORGE__PROVIDERS__SEEDANCE__T2V_ENDPOINT` / `...__I2V_ENDPOINT`.

Confirmed valid 2026-07-18 (fal routed a request past the model to the balance check).

## Inputs
`generate(prompt, *, duration_s=5.0, image_url=None)` → `AssetRef` (mp4).
- `aspect_ratio="9:16"`, `resolution="720p"`, `duration` snapped to `"5"` or `"10"`.

## Cost
~$0.15–0.50/clip (Seedance 1.0 pro); bounded by `generate.default_cost_ceiling_usd` (3.0).
**Requires funded fal balance** — an exhausted balance raises `NonRetriableError`
("User is locked. Exhausted balance.").

## Config flip (local.toml)
```toml
[providers]
video_gen = "seedance"   # was "dryrun"
```
Plus `REELFORGE__GENERATE__ALLOW_PAID=true` (already in `.env`).

## DryRun
When `REELFORGE_PROFILE=dryrun` (or `allow_paid=false`), the registry returns the
DryRun video-gen impl — no fal calls. Tests stay offline.
