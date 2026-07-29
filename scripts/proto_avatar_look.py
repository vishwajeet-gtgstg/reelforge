"""Prototype the avatar look. Two free backends:

  - pollinations (DEFAULT, works in India): Flux via image.pollinations.ai, no key, no region
    gate. Text-only → fixed seed + identical identity block keep STYLE consistent; the FACE
    drifts between outfits (true face-lock needs a LoRA or paid Nano Banana — next phase).
  - gemini: Nano Banana reference-image editing (best consistency), BUT the free tier is
    BLOCKED in India (limit: 0). Only works from a free-tier region or paid.

Run:
    uv run python scripts/proto_avatar_look.py                 # pollinations, free
    IMAGE_BACKEND=gemini uv run python scripts/proto_avatar_look.py   # if not in India / paid

Env:
    IMAGE_BACKEND     pollinations (default) | gemini
    GEMINI_API_KEY    required if backend=gemini
    GEMINI_IMAGE_MODEL  default "gemini-2.5-flash-image"
    AVATAR_SPEC       default "data/avatars/anaya.yaml"
    AVATAR_OUTDIR     default "data/proto_avatar"
    AVATAR_SEED       default 42 (fixed seed = style consistency on pollinations)
    POLL_MODEL        default "flux" ; POLL_WxH default "720x1280"
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import quote

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _b64(path: Path) -> tuple[str, str]:
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return mime, base64.b64encode(path.read_bytes()).decode()


def _identity(spec: dict) -> str:
    """Compose the locked physical identity string prepended to every prompt (consistency)."""
    idn = spec.get("identity", {})
    la = spec.get("locked_appearance", {})
    bits = [str(idn.get(k)) for k in ("age", "ethnicity", "gender") if idn.get(k)]
    bits += [str(la.get(k)) for k in ("skin", "hair", "eyes", "face", "body") if la.get(k)]
    return ", ".join(bits)


# --- backends -----------------------------------------------------------------

def gen_gemini(api_key: str, model: str, prompt: str, ref: Path | None) -> tuple[bytes, str]:
    parts: list[dict] = []
    if ref is not None:
        mime, data = _b64(ref)
        parts.append({"inline_data": {"mime_type": mime, "data": data}})
    parts.append({"text": prompt})
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]}}
    backoff = [8, 20, 45]
    for attempt in range(len(backoff) + 1):
        r = httpx.post(API.format(model=model), params={"key": api_key}, json=body, timeout=240)
        if r.status_code < 400:
            break
        txt = r.text
        if "limit: 0" in txt or "prepayment" in txt.lower():
            raise RuntimeError("GEMINI FREE TIER BLOCKED (India / no credits) — use pollinations.")
        if r.status_code in (429, 503) and attempt < len(backoff):
            print(f"    [rate-limited {r.status_code}, retry in {backoff[attempt]}s…]")
            time.sleep(backoff[attempt]); continue
        raise RuntimeError(f"HTTP {r.status_code}: {txt[:600]}")
    for part in r.json()["candidates"][0]["content"]["parts"]:
        if "inline_data" in part:
            d = part["inline_data"]
            return base64.b64decode(d["data"]), d.get("mime_type", "image/png").split("/")[-1]
    raise RuntimeError("No image in response: " + json.dumps(r.json())[:400])


def gen_pollinations(prompt: str, seed: int, model: str, wxh: str) -> tuple[bytes, str]:
    w, h = wxh.split("x")
    url = (f"https://image.pollinations.ai/prompt/{quote(prompt)}"
           f"?width={w}&height={h}&model={model}&seed={seed}&nologo=true")
    r = httpx.get(url, timeout=180, follow_redirects=True)
    if r.status_code >= 400 or not r.content:
        raise RuntimeError(f"Pollinations HTTP {r.status_code}: {r.text[:300]}")
    return r.content, "jpeg"  # returns JPEG bytes


def main() -> int:
    backend = os.environ.get("IMAGE_BACKEND", "pollinations").lower()
    spec_path = ROOT / os.environ.get("AVATAR_SPEC", "data/avatars/anaya.yaml")
    spec = yaml.safe_load(spec_path.read_text())
    out = ROOT / os.environ.get("AVATAR_OUTDIR", "data/proto_avatar")
    out.mkdir(parents=True, exist_ok=True)
    seed = int(os.environ.get("AVATAR_SEED", "42"))
    ident = _identity(spec)

    print(f"backend={backend}  seed={seed}  character={spec['display_name']}  out={out.relative_to(ROOT)}")
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
    pmodel = os.environ.get("POLL_MODEL", "flux")
    pwxh = os.environ.get("POLL_WxH", "720x1280")

    def run(label: str, prompt: str, ref: Path | None, name: str) -> Path:
        print(f"[+] {label}…")
        if backend == "gemini":
            img, ext = gen_gemini(api_key, model, prompt, ref)
        else:
            img, ext = gen_pollinations(prompt, seed, pmodel, pwxh)
        p = out / f"{name}.{ext}"
        p.write_bytes(img)
        print(f"    saved {p.relative_to(ROOT)}  ({len(img)//1024} KB)")
        time.sleep(2)  # be polite to the free service
        return p

    # 1) Base portrait
    base = run("base portrait", spec["base_prompt"].strip(), ref=None, name="00_base")

    # 2) Variants — pollinations has no reference input, so prepend the full identity block
    for v in spec.get("variants", []):
        if backend == "gemini":
            prompt = v["prompt"].strip()                      # uses base image as reference
        else:
            prompt = (f"Photorealistic full-body of {ident}. {v['prompt'].strip()} "
                      f"high detail, realistic skin, professional photography.")
        run(f"variant {v['name']}", prompt, ref=(base if backend == "gemini" else None), name=v["name"])

    print(f"\nDONE — {len(spec.get('variants', [])) + 1} images in {out.relative_to(ROOT)}/")
    print("Review them: keep the look, tweak data/avatars/anaya.yaml, or change AVATAR_SEED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
