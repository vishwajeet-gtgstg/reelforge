"""Viggle motion-transfer dance: our avatar image + a Viggle dance template -> dance video.

Docs: https://docs.viggle.ai  (base https://apis.viggle.ai, Bearer auth, ~1 credit/sec).

Modes:
  template  (default): import a Viggle template by id -> preprocess avatar -> render.
                     Needs VIGGLE_TEMPLATE_ID (or a template URL we parse the id from).
  ondemand:           POST /api/render with ref_image + a driving_video file.
                     Needs DRIVING_VIDEO.

Run:
  VIGGLE_API_KEY=... VIGGLE_TEMPLATE_ID=<id> uv run python scripts/viggle_dance.py
  VIGGLE_API_KEY=... MODE=ondemand DRIVING_VIDEO=data/dance.mp4 uv run python scripts/viggle_dance.py

Env:
  VIGGLE_API_KEY       required
  MODE                 template (default) | ondemand
  REF_IMAGE            avatar image (default the swapped epic_01-on-body)
  VIGGLE_TEMPLATE_ID   template id OR full viggle.ai template URL (template mode)
  DRIVING_VIDEO        dance reference .mp4 (ondemand mode)
  VIGGLE_OUT           output path (default data/proto_avatar/dance_reel.mp4)
"""
from __future__ import annotations

import os, sys, time
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://apis.viggle.ai"
KEY = os.environ.get("VIGGLE_API_KEY")
MODE = os.environ.get("MODE", "template").lower()
REF = ROOT / os.environ.get("REF_IMAGE", "data/proto_avatar/swapped_epic_01_seed101_onto_epic_03_seed303.png")
OUT = ROOT / os.environ.get("VIGGLE_OUT", "data/proto_avatar/dance_reel.mp4")

if not KEY:
    print("ERROR: set VIGGLE_API_KEY (https://docs.viggle.ai -> Get API Key)"); sys.exit(2)
if not REF.exists():
    print(f"ERROR: avatar image not found: {REF}"); sys.exit(2)

H = {"Authorization": f"Bearer {KEY}"}


def poll(job_id: str) -> dict:
    print(f"job_id={job_id} — polling (every 5s)…")
    for _ in range(180):  # up to 15 min
        s = httpx.get(f"{BASE}/api/render/{job_id}", headers=H, timeout=60).json()
        st = s.get("status", "?")
        print(f"  status={st}", flush=True)
        if st == "complete":
            return s
        if st in ("failed", "error"):
            print(f"FAILED response: {s}"); sys.exit(1)
        time.sleep(5)
    print("TIMEOUT waiting for render"); sys.exit(1)


def download(url: str) -> None:
    data = httpx.get(url, timeout=300, follow_redirects=True).content
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print(f"DONE — saved {OUT.relative_to(ROOT)} ({len(data) // 1024} KB)")


# --- template mode ----------------------------------------------------------
if MODE == "template":
    tmpl = os.environ.get("VIGGLE_TEMPLATE_ID", "")
    if tmpl.startswith("http"):
        qs = parse_qs(urlparse(tmpl).query)
        tmpl = qs.get("template_id", qs.get("id", [""]))[0] or tmpl.rstrip("/").split("/")[-1]
    if not tmpl:
        print("ERROR: set VIGGLE_TEMPLATE_ID (a viggle.ai dance template id or URL)"); sys.exit(2)

    print(f"[1/3] importing template {tmpl}…")
    r = httpx.post(f"{BASE}/api/scenes/import", headers={**H, "Content-Type": "application/json"},
                   json={"template_id": tmpl}, timeout=120)
    if r.status_code >= 400:
        print(f"scene import failed {r.status_code}: {r.text[:400]}"); sys.exit(1)
    scene_id = r.json().get("scene_id")
    print(f"      scene_id={scene_id}")

    print(f"[2/3] preprocessing avatar {REF.name}…")
    with open(REF, "rb") as img:
        r = httpx.post(f"{BASE}/api/characters/preprocess", headers=H,
                       files={"image": (REF.name, img, "image/png")},
                       data={"name": "anaya"}, timeout=120)
    if r.status_code >= 400:
        print(f"character preprocess failed {r.status_code}: {r.text[:400]}"); sys.exit(1)
    char_id = r.json().get("character_id")
    print(f"      character_id={char_id}")

    print("[3/3] rendering…")
    r = httpx.post(f"{BASE}/api/render", headers=H,
                   data={"character_id": char_id, "scene_id": scene_id}, timeout=120)
    if r.status_code >= 400:
        print(f"render submit failed {r.status_code}: {r.text[:400]}"); sys.exit(1)
    job_id = r.json().get("job_id") or r.json().get("id")
    done = poll(job_id)
    download(done.get("cdn_url") or done.get("video_url"))

# --- on-demand mode ---------------------------------------------------------
else:
    drive = ROOT / os.environ.get("DRIVING_VIDEO", "data/dance_ref.mp4")
    if not drive.exists():
        print(f"ERROR: driving video not found: {drive}"); sys.exit(2)
    print(f"on-demand render: avatar={REF.name}  dance={drive.name}")
    with open(REF, "rb") as ri, open(drive, "rb") as dv:
        r = httpx.post(f"{BASE}/api/render", headers=H, timeout=120,
                       files={"ref_image": (REF.name, ri, "image/png"),
                              "driving_video": (drive.name, dv, "video/mp4")})
    if r.status_code >= 400:
        print(f"render submit failed {r.status_code}: {r.text[:400]}"); sys.exit(1)
    job_id = r.json().get("job_id") or r.json().get("id")
    done = poll(job_id)
    download(done.get("cdn_url") or done.get("video_url"))
