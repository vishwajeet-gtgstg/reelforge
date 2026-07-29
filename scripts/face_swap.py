"""Face-swap: lock ONE avatar face onto other body/pose images (InsightFace inswapper, local/free).

Proves the 'consistent avatar' concept: the chosen face (default epic_01) is swapped onto other
generated bodies so the SAME woman appears in every pose/outfit.

Run in an isolated overlay:
  uv run --with insightface --with onnxruntime --with opencv-python --with onnx \
         python scripts/face_swap.py

Env:
    SOURCE   default "data/proto_avatar/epic_01_seed101.png"   (the locked face)
    TARGETS  default two other epic bodies (comma-separated)
"""
from __future__ import annotations

import os, sys, urllib.request
from pathlib import Path

import cv2
import numpy as np  # noqa: F401  (insightface dep)
import insightface
from insightface.app import FaceAnalysis

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "data" / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
SWAPPER = MODEL_DIR / "inswapper_128.onnx"
SWAPPER_URL = "https://huggingface.co/ashleykleynhans/inswapper/resolve/main/inswapper_128.onnx"

SOURCE = ROOT / os.environ.get("SOURCE", "data/proto_avatar/epic_01_seed101.png")
_targets_def = ("data/proto_avatar/epic_03_seed303.png,"
                "data/proto_avatar/epic_05_seed505.png")
TARGETS = [ROOT / t for t in os.environ.get("TARGETS", _targets_def).split(",")]
OUT = ROOT / "data/proto_avatar"

if not SWAPPER.exists():
    print("downloading inswapper_128.onnx (~520 MB, one time)…", flush=True)
    urllib.request.urlretrieve(SWAPPER_URL, SWAPPER)
    print(f"  saved {SWAPPER.relative_to(ROOT)}", flush=True)

print("initializing face analysis (downloads buffalo_l on first run, ~300 MB)…", flush=True)
app = FaceAnalysis(name="buffalo_l")
app.prepare(ctx_id=-1, det_size=(640, 640))            # CPU provider — reliable
swapper = insightface.model_zoo.get_model(str(SWAPPER))

src = cv2.imread(str(SOURCE))
src_faces = app.get(src)
if not src_faces:
    print(f"ERROR: no face detected in source {SOURCE.name}"); sys.exit(1)
src_faces.sort(key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]), reverse=True)
src_face = src_faces[0]
print(f"locked face from {SOURCE.name}\n")

for t in TARGETS:
    tgt = cv2.imread(str(t))
    if tgt is None:
        print(f"  skip {t.name} (unreadable)"); continue
    faces = app.get(tgt)
    if not faces:
        print(f"  skip {t.name} (no face detected)"); continue
    out_img = tgt.copy()
    for f in faces:
        out_img = swapper.get(out_img, f, src_face, paste_back=True)
    op = OUT / f"swapped_{SOURCE.stem}_onto_{t.stem}.png"
    cv2.imwrite(str(op), out_img)
    print(f"  saved {op.relative_to(ROOT)}")

print("\nDONE — swapped images in data/proto_avatar/")
