"""Photoreal fair-Punjaban FACES via free Flux HF Space (multimodalart/FLUX.1-merged).

Free, no key, runs on HF's GPU (not the 16 GB Mac). Flux makes far better, less-uncanny
faces than local SD1.5. This is the "get a genuinely good face" step.

Run:  uv run --with gradio_client python scripts/flux_face.py
Env:  FACE_SEEDS default "11,22,33,44"; PROMPT override.
"""
from __future__ import annotations
import os, shutil
from pathlib import Path
from gradio_client import Client

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/proto_avatar"
OUT.mkdir(parents=True, exist_ok=True)
SEEDS = [int(s) for s in os.environ.get("FACE_SEEDS", "11,22,33,44").split(",")]
PROMPT = os.environ.get(
    "PROMPT",
    "close-up portrait photograph of a beautiful fair-skinned North Indian Punjabi woman in her "
    "early twenties, sweet gentle smile, looking directly at the camera, long dark brown hair, "
    "soft natural makeup, glowing flawless skin, warm soft window light, shallow depth of field, "
    "photorealistic, 85mm lens, high detail, natural, real person")

print("connecting to multimodalart/FLUX.1-merged (free Flux HF Space)…", flush=True)
c = Client("multimodalart/FLUX.1-merged", verbose=False)

for i, seed in enumerate(SEEDS, 1):
    print(f"[{i}/{len(SEEDS)}] seed={seed} generating (may queue)…", flush=True)
    res, used = c.predict(prompt=PROMPT, seed=seed, randomize_seed=False,
                          width=1024, height=1024, guidance_scale=3.5,
                          num_inference_steps=16, api_name="/infer")
    p = Path(res) if isinstance(res, str) else Path(res.get("path") or res.get("url"))
    out = OUT / f"flux_face_{i:02d}_seed{int(used)}.png"
    shutil.copy(p, out)
    print(f"   saved {out.relative_to(ROOT)}", flush=True)

print("DONE — Flux faces in data/proto_avatar/")
