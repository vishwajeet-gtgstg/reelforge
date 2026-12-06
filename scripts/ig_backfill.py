#!/usr/bin/env python3
"""ig_backfill.py — post IG Reels for clips that have a YouTube Short but no IG media yet.

Walks <runs-root>/*/clips.json and <runs-root>/<subdir>/clips.json; for every clip
with yt_video_id and no ig_media_id, cross-posts the SAME rendered reel to
Instagram (fal CDN mirror — no tunnel). Zero YouTube quota used.

Usage:
  uv run python scripts/ig_backfill.py data/stream/runs/RC9yLEWgpWg [--dry]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("REELFORGE_PROFILE", "local")
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from reelforge.core.logging import get_logger  # noqa: E402

log = get_logger("reelforge.ig_backfill")


def _env_setup() -> None:
    p = _ROOT / ".env"
    if p.exists():
        for line in p.read_text(errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k, v)


def backfill_dir(run_dir: Path, dry: bool = False) -> int:
    cj = run_dir / "clips.json"
    if not cj.exists():
        return 0
    data = json.loads(cj.read_text())
    clips = data["clips"] if isinstance(data, dict) and "clips" in data else data
    if not isinstance(clips, list):
        return 0
    todo = [c for c in clips if c.get("yt_video_id") and not c.get("ig_media_id")]
    if not todo:
        return 0

    from reelforge.core.types import PublishRequest, Snippet
    from reelforge.publish.instagram import InstagramPublisher
    from reelforge.stream.groq_chunks import _make_ctx

    ctx = _make_ctx()
    posted = 0
    for c in todo:
        meta = c.get("meta") or {}
        reel = run_dir / meta.get("file", "")
        if not reel.exists():
            log.warning("ig_backfill.missing_reel", dir=str(run_dir), file=meta.get("file"))
            continue
        title = meta.get("title") or "GTA 6 clip"
        thumb = run_dir / meta.get("thumb", "")
        if dry:
            log.info("ig_backfill.dry", yt=c["yt_video_id"], title=title[:50])
            continue
        ig_ref = ctx.assets.put(str(reel), tenant_id="self", kind="reel",
                                mime="video/mp4", original_name=reel.name,
                                duration_ms=c.get("end_ms", 0) - c.get("start_ms", 0),
                                width=1080, height=1920)
        ig_thumb = (ctx.assets.put(str(thumb), tenant_id="self", kind="thumb",
                                   mime="image/jpeg", original_name=thumb.name)
                    if thumb.exists() else None)
        post = PublishRequest(reel_ref=ig_ref, thumb_ref=ig_thumb, platform="instagram",
                              privacy="public",
                              snippet=Snippet(title=title[:100],
                                              description=(meta.get("description") or "")[:400],
                                              tags=meta.get("hashtags") or [], category_id="20"),
                              hook=title[:100], body=(meta.get("description") or "")[:200])
        res = InstagramPublisher().publish(post, tenant_id="self")
        c["ig_media_id"] = res.external_id
        log.info("ig_backfill.posted", yt=c["yt_video_id"], ig=res.external_id)
        posted += 1
        time.sleep(6)
    if not dry:
        cj.write_text(json.dumps(data, indent=1))
    return posted


def main() -> int:
    ap = argparse.ArgumentParser(description="backfill IG Reels for published YT clips")
    ap.add_argument("roots", nargs="+", help="run dirs (or a parent to walk)")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    _env_setup()
    total = 0
    for root_s in a.roots:
        root = Path(root_s)
        dirs = sorted({p.parent for p in root.rglob("clips.json")})
        for d in dirs:
            try:
                total += backfill_dir(d, a.dry)
            except Exception as e:  # noqa: BLE001
                log.warning("ig_backfill.error", dir=str(d), error=str(e)[:150])
    log.info("ig_backfill.done", posted=total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
