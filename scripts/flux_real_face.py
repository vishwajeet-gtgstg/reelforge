"""Push Flux toward REAL-HUMAN (not AI/animation): gritty photoreal prompt + more steps + film grain.

Same free Flux HF Space (multimodalart/FLUX.1-merged) but: (1) prompt forces real-skin texture,
imperfections, amateur smartphone, film grain, NOT-CGI; (2) 28 steps for coherent detail;
(3) subtle film-grain + desat post-process to kill the too-clean digital "animation" look.

Run:  uv run --with gradio_client --with pillow --with numpy python scripts/flux_real_face.py
Env:  FACE_SEEDS default "51,52,53,54"
"""
from __future__ import annotations
import os
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
from gradio_client import Client

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/proto_avatar"
OUT.mkdir(parents=True, exist_ok=True)
SEEDS = [int(s) for s in os.environ.get("FACE_SEEDS", "51,52,53,54").split(",")]

PROMPT = (
    "RAW unretouched candid smartphone photograph of a real fair-skinned North Indian Punjabi "
    "woman in her early twenties, genuine natural smile, real skin with fine texture, subtle pores "
    "and slight imperfections, barely-there natural makeup, messy natural dark brown hair, ordinary "
    "everyday setting, soft flat window daylight, taken by an amateur friend, realistic natural "
    "colors, fine 35mm film grain, NOT a 3d render, NOT digital art, NOT CGI, NOT illustration, "
    "NOT smooth, NOT airbrushed, NOT plastic, real person, candid snapshot, mundane background")

print("connecting to multimodalart/FLUX.1-merged (gritty-photoreal, 28 steps)…", flush=True)
c = Client("multimodalart/FLUX.1-merged", verbose=False)

for i, seed in enumerate(SEEDS, 1):
    print(f"[{i}/{len(SEEDS)}] seed={seed} generating (may queue)…", flush=True)
    res, used = c.predict(prompt=PROMPT, seed=seed, randomize_seed=False,
                          width=1024, height=1024, guidance_scale=3.5,
                          num_inference_steps=28, api_name="/infer")
    p = Path(res) if isinstance(res, str) else Path(res.get("path") or res.get("url"))
    img = Image.open(p).convert("RGB")
    # de-AI post-process: subtle film grain + tiny desaturate + faint soften of over-sharpness
    arr = np.array(img).astype(np.float32)
    arr += np.random.normal(0, 7.0, arr.shape)          # film grain
    arr *= 0.96                                          # tiny desaturation (less "digital pop")
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    out = OUT / f"real_face_{i:02d}_seed{int(used)}.png"
    Image.fromarray(arr).save(out)
    print(f"   saved {out.relative_to(ROOT)}", flush=True)

print("DONE — gritty-photoreal faces in data/proto_avatar/")
