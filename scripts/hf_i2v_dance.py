"""Free image-to-video dance via the Wan-AI/Wan2.1 HuggingFace Space (Gradio API).

Runs on HF's GPU (free, no key, no local compute). Async flow: submit /i2v_generation_async,
poll /status_refresh until generated_video is ready, save it. The Space can be queued/busy, so
this may take several minutes.

Run:  uv run --with gradio_client python scripts/hf_i2v_dance.py
Env:
  IMAGE   avatar image to animate (default the swapped epic_01 body)
  PROMPT  motion description (default a tasteful dance)
  OUT     output mp4 (default data/proto_avatar/dance_reel.mp4)
"""
from __future__ import annotations

import os, sys, time, shutil
from pathlib import Path

from gradio_client import Client, handle_file

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / os.environ.get("IMAGE", "data/proto_avatar/swapped_epic_01_seed101_onto_epic_03_seed303.png")
OUT = ROOT / os.environ.get("OUT", "data/proto_avatar/dance_reel.mp4")
PROMPT = os.environ.get("PROMPT", "the young woman dancing gracefully, gentle hip swaying, soft smile, "
                                   "flowing hair, smooth natural motion, cinematic, upbeat")

if not IMAGE.exists():
    print(f"ERROR: image not found {IMAGE}"); sys.exit(2)

print(f"connecting to Wan-AI/Wan2.1 (free HF Space)…", flush=True)
c = Client("Wan-AI/Wan2.1", verbose=False)

print(f"submitting I2V: image={IMAGE.name}\n  prompt={PROMPT}", flush=True)
r = c.predict(prompt=PROMPT, image=handle_file(str(IMAGE)),
              watermark_wan=False, seed=42, api_name="/i2v_generation_async")
print(f"submitted. cost={r[0]}s ETA={r[1]}s — polling /status_refresh…", flush=True)

for i in range(180):  # up to ~30 min
    try:
        v = c.predict(api_name="/status_refresh")
    except Exception as e:  # noqa: BLE001
        print(f"  [{i}] status error: {str(e)[:120]}"); time.sleep(15); continue
    vid = v[0]  # generated_video dict | None
    if vid and isinstance(vid, dict) and vid.get("video"):
        src = vid["video"]
        OUT.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, OUT)
        print(f"\nDONE — saved {OUT.relative_to(ROOT)} (from {src})")
        break
    if i % 3 == 0:
        print(f"  [{i}] not ready yet (cost={v[1]}s ETA={v[2]}s)…", flush=True)
    time.sleep(10)
else:
    print("TIMEOUT — Space still queued/running. Try again later."); sys.exit(1)
