"""SDXL photoreal glamour — fair Punjaban girl, with figure, much less 'AI' look than SD1.5.

Run in an ISOLATED overlay (don't pollute reelforge's lock):
  uv run --with diffusers --with 'transformers<5' --with accelerate --with safetensors \
         python scripts/proto_sdxl_girl.py

Env:
    SDXL_REPO     default "RunDiffusion/Juggernaut-XL-v9"
    FACE_SEEDS    default "11,22,33,44,55,66"
    SDXL_WxH      default "832x1216" (SDXL-native portrait; shows face + figure)
    IMG_PREFIX    default "sdxl"
    FACE_OUTDIR   default "data/proto_avatar"
"""
from __future__ import annotations

import os, sys
from pathlib import Path

import torch
from diffusers import StableDiffusionXLPipeline

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / os.environ.get("FACE_OUTDIR", "data/proto_avatar")
OUT.mkdir(parents=True, exist_ok=True)
SEEDS = [int(s) for s in os.environ.get("FACE_SEEDS", "11,22,33,44,55,66").split(",")]
PREFIX = os.environ.get("IMG_PREFIX", "sdxl")
REPO = os.environ.get("SDXL_REPO", "RunDiffusion/Juggernaut-XL-v9")
W, H = (int(x) for x in os.environ.get("SDXL_WxH", "832x1216").split("x"))

POS = ("a candid photorealistic Instagram photo of a gorgeous 22-year-old North Indian Punjabi woman, "
       "fair wheatish-fair skin, sharp attractive Punjabi facial features, sweet pretty face, warm "
       "gentle smile, long dark brown hair, voluptuous curvy hourglass figure, wearing a fitted stylish "
       "outfit, three-quarter body pose, soft natural daylight, shallow depth of field, realistic skin, "
       "highly detailed")
NEG = ("AI generated, plastic, waxy, CGI, 3d, render, cartoon, anime, illustration, doll, painting, "
       "scary, uncanny, harsh, masculine, East Asian, Japanese, chinese, deformed, distorted, bad face, "
       "asymmetric eyes, bad anatomy, extra fingers, mutated hands, blurry, low quality, oversaturated, "
       "airbrushed, cropped, out of frame")

print(f"loading {REPO} (SDXL fp16 variant + upcast VAE — fixes black frames on MPS)…", flush=True)
pipe = StableDiffusionXLPipeline.from_pretrained(
    REPO, torch_dtype=torch.float16, variant="fp16", use_safetensors=True,
).to("mps")
pipe.enable_attention_slicing()   # keep within 16 GB
# SDXL fp16 VAE → BLACK frames on MPS (upcast_vae is broken in this diffusers). Decoding on CPU
# in fp32 is reliable: the heavy UNet still runs fast on MPS, only the small VAE decode is on CPU.
pipe.vae.to("cpu")
pipe.vae.to(torch.float32)
try:
    pipe.set_progress_bar_config(disable=True)
except Exception:
    pass
print(f"model ready — generating {len(SEEDS)} candidates at {W}x{H} (SDXL, ~90s each)…", flush=True)

from PIL import Image
import numpy as np
for i, seed in enumerate(SEEDS, 1):
    g = torch.Generator("mps").manual_seed(seed)
    latents = pipe(POS, negative_prompt=NEG, width=W, height=H,
                   num_inference_steps=30, guidance_scale=6.5, generator=g,
                   output_type="latent").images
    with torch.no_grad():
        scaled = latents.to("cpu").float() / pipe.vae.config.scaling_factor
        img_t = pipe.vae.decode(scaled).sample
    img_t = (img_t / 2 + 0.5).clamp(0, 1)
    img = Image.fromarray((img_t[0].permute(1, 2, 0).numpy() * 255).astype("uint8"))
    mean = float(np.array(img).mean())
    p = OUT / f"{PREFIX}_{i:02d}_seed{seed}.png"
    img.save(p)
    flag = "  ⚠ BLACK FRAME" if mean < 1 else ""
    print(f"[{i}/{len(SEEDS)}] saved {p.relative_to(ROOT)}  (mean={mean:.1f}{flag})", flush=True)

print(f"\nDONE — {len(SEEDS)} candidates in {OUT.relative_to(ROOT)}/")
