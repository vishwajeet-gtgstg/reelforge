"""Photorealistic avatar FACE candidates via local Stable Diffusion (Realistic Vision V6).

Runs entirely on the M3 (MPS) — free, offline, India-proof. Realistic Vision V6 is a lightweight
SD1.5 checkpoint (~2 GB) tuned for genuinely human-looking faces (skin pores, imperfections) — far
more realistic than Pollinations' SANA.

Run in an ISOLATED overlay so reelforge's lockfile is untouched:
    uv run --with diffusers --with 'transformers<5' --with accelerate --with safetensors \
           python scripts/proto_face_local.py

Env:
    FACE_SEEDS   default "101,202,303,404,505,606"
    FACE_OUTDIR  default "data/proto_avatar"
    RV_CKPT      default Realistic Vision V6 (safetensors)
"""
from __future__ import annotations

import os, sys
from pathlib import Path

import torch
from diffusers import StableDiffusionPipeline

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / os.environ.get("FACE_OUTDIR", "data/proto_avatar")
OUT.mkdir(parents=True, exist_ok=True)
SEEDS = [int(s) for s in os.environ.get("FACE_SEEDS", "101,202,303,404,505,606").split(",")]
PREFIX = os.environ.get("IMG_PREFIX", "girl")

RV_REPO = os.environ.get("RV_REPO", "SG161222/Realistic_Vision_V6.0_B1_noVAE")

POS = ("RAW candid photo, beautiful 22-year-old North Indian Punjabi woman, fair wheatish skin, "
       "sharp Punjabi facial features, sweet pretty face, warm smile, long dark brown hair, "
       "voluptuous curvy hourglass figure, wearing a fitted stylish outfit, three-quarter body "
       "pose, figure visible, soft natural daylight, realistic skin, natural, highly detailed, 8k")
NEG = ("East Asian, Japanese, chinese, korean, plastic, waxy, CGI, airbrushed, doll, anime, "
       "scary, uncanny, harsh, masculine, deformed, distorted, ugly, bad face, asymmetric eyes, "
       "extra fingers, mutated hands, bad anatomy, extra limbs, blurry, low quality, cropped, text")

print(f"loading {RV_REPO} via from_pretrained (fp32 + attention slicing — reliable on MPS)…", flush=True)
pipe = StableDiffusionPipeline.from_pretrained(
    RV_REPO, torch_dtype=torch.float32,          # fp16 → black frames on MPS; fp32 is correct
    safety_checker=None, requires_safety_checker=False,
).to("mps")
pipe.enable_attention_slicing()   # keeps fp32 inside 16 GB so it doesn't swap-thrash
try:
    pipe.set_progress_bar_config(disable=True)
except Exception:
    pass
print(f"model ready — generating {len(SEEDS)} face candidates at 512x768 (fp32, ~60-75s each)…", flush=True)

for i, seed in enumerate(SEEDS, 1):
    g = torch.Generator("mps").manual_seed(seed)
    img = pipe(POS, negative_prompt=NEG, width=512, height=768,
               num_inference_steps=28, guidance_scale=7.0, generator=g).images[0]
    import numpy as np
    mean = float(np.array(img).mean())
    p = OUT / f"{PREFIX}_{i:02d}_seed{seed}.png"
    img.save(p)
    flag = "  ⚠ BLACK FRAME" if mean < 1 else ""
    print(f"[{i}/{len(SEEDS)}] saved {p.relative_to(ROOT)}  (mean_pixel={mean:.1f}{flag})", flush=True)

print(f"\nDONE — {len(SEEDS)} candidates in {OUT.relative_to(ROOT)}/")
