"""Face-swap a locked avatar face onto every frame of a driving VIDEO (InsightFace inswapper).

This is the FREE dancing-avatar engine: take a free stock dance video (Pexels/Pixabay/yt-dlp
CC clip) + one avatar face (B1/B2/B3) -> the avatar "dances" in the video, for ₹0. No fal,
no Viggle. Original audio is preserved (muxed back) so the music stays.

Run in an isolated overlay:
  uv run --with insightface --with onnxruntime --with opencv-python --with onnx --with numpy \
         python scripts/face_swap_video.py

Env:
    SOURCE   avatar face image (required) — e.g. data/avatars/aarohi_b_41.png
    VIDEO    driving video .mp4 with a person (required)
    OUT      output path (default data/avatars/swapped_dance.mp4)
    DET_SIZE face detect size (default 640; lower = faster)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import insightface
from insightface.app import FaceAnalysis

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "data" / "models"
SWAPPER = MODEL_DIR / "inswapper_128.onnx"

SOURCE = ROOT / os.environ.get("SOURCE", "")
VIDEO = ROOT / os.environ.get("VIDEO", "")
OUT = ROOT / os.environ.get("OUT", "data/avatars/swapped_dance.mp4")
DET = int(os.environ.get("DET_SIZE", "640"))

if not SOURCE.exists():
    print("ERROR: set SOURCE=<avatar face image>"); sys.exit(2)
if not VIDEO.exists():
    print(f"ERROR: driving video not found: {VIDEO}"); sys.exit(2)

print("init face analysis (buffalo_l, ~300MB first run)…", flush=True)
app = FaceAnalysis(name="buffalo_l")
app.prepare(ctx_id=-1, det_size=(DET, DET))                 # CPU
swapper = insightface.model_zoo.get_model(str(SWAPPER))

src = cv2.imread(str(SOURCE))
src_faces = app.get(src)
if not src_faces:
    print(f"ERROR: no face in source {SOURCE.name}"); sys.exit(1)
src_faces.sort(key=lambda f: (f.bbox[2]-f.bbox[0])*(f.bbox[3]-f.bbox[1]), reverse=True)
src_face = src_faces[0]
print(f"locked face from {SOURCE.name}\n")

cap = cv2.VideoCapture(str(VIDEO))
fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False); tmp.close()
fourcc = cv2.VideoWriter_fourcc(*"mp4v")
writer = cv2.VideoWriter(tmp.name, fourcc, fps, (w, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))))

i = 0
while True:
    ok, frame = cap.read()
    if not ok:
        break
    try:
        faces = app.get(frame)
        for f in faces:
            frame = swapper.get(frame, f, src_face, paste_back=True)
    except Exception as e:  # noqa: BLE001 — keep partial frame if a swap fails
        print(f"  frame {i}: swap error {str(e)[:60]}")
    writer.write(frame)
    i += 1
    if i % 30 == 0:
        print(f"  {i}/{n or '?'} frames", flush=True)
cap.release(); writer.release()
print(f"\nswapped {i} frames -> {tmp.name}")

# Mux the original audio back onto the swapped video (ffmpeg).
OUT.parent.mkdir(parents=True, exist_ok=True)
subprocess.run(
    ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp.name, "-i", str(VIDEO),
     "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "libx264", "-pix_fmt", "yuv420p",
     "-shortest", str(OUT)],
    check=True, timeout=600,
)
try:
    os.unlink(tmp.name)
except OSError:
    pass
print(f"DONE — saved {OUT.relative_to(ROOT)}")
