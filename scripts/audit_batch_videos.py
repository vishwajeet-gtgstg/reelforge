#!/usr/bin/env python3
"""Per-client AI Visibility Audit videos — one CUSTOMIZED video per client.

For each client in kre8on-platform/.../clients.json it builds a 5-scene video
where the on-screen query, the competitors ChatGPT recommends, and the audit
page (name + real score + "not mentioned") are ALL that client's real data —
pulled from clients.json + data/<slug>.json (the same source that produced the
PDFs in out/), so the video matches the PDF each client receives.

Efficiency: the narration is identical for every client (it only ever says
"you/your"), so the audio is rendered ONCE and reused. Scenes 3 (the
"average score under 20" benchmark) and 5 (the CTA) are also generic, so their
clips are rendered once. Only scenes 1 (typed query), 2 (competitors) and 4
(the audit page) are rendered per client.

Output: data/audit_campaign/videos/<slug>.mp4   (101 files)

Usage:
  uv run python scripts/audit_batch_videos.py one apex-physiotherapy-and-sports-rehab
  uv run python scripts/audit_batch_videos.py shots apex-physiotherapy-and-sports-rehab
  uv run python scripts/audit_batch_videos.py all [--force] [--limit N] [--start N]
"""
from __future__ import annotations

import argparse
import html as _html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
# Reuse the proven TTS / mux / concat helpers + voice settings from the single-video driver.
from audit_browser_video import (  # noqa: E402
    SCENES as SINGLE_SCENES, VOICE, RATE, FPS, tts, mux, concat, _probe_dur,
)

SCENES_DIR = Path(__file__).resolve().parent / "audit_scenes"
TPL = SCENES_DIR / "tpl"
KRE8ON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template")
CLIENTS_JSON = KRE8ON / "clients.json"
DATA_DIR = KRE8ON / "data"

OUT_DIR = ROOT / "data" / "audit_campaign"
VIDEOS = OUT_DIR / "videos"
WORK = OUT_DIR / "_batch_work"
SHARED = WORK / "shared"          # shared TTS mp3s + generic scene clips
CLIENT_WORK = WORK / "clients"    # per-client intermediate scene clips

# Scene 3 (score benchmark) and scene 5 (CTA) are generic — reuse the static files.
STATIC_SCENE3 = SCENES_DIR / "scene3_score.html"
STATIC_SCENE5 = SCENES_DIR / "scene5_cta.html"

LANDSCAPE = ["ChatGPT", "Gemini", "Google AI", "Perplexity", "Claude"]
NARR = {k: narr for k, _, narr in SINGLE_SCENES}   # scene_key -> narration text


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #
def _first_name(full: str) -> str:
    clean = re.sub(r"^(Dr|Mr|Ms|Mrs|CA|Er|Advocate|Chef)\.?\s+", "", full or "", flags=re.I)
    return clean.split()[0] or "there"


def _cap_intro(intro: str, max_words: int = 16) -> str:
    """Keep just the lead-in clause so the competitor list + callout have time to appear."""
    words = intro.split()
    if len(words) <= max_words:
        return intro
    window = " ".join(words[: max_words + 6])
    m = re.search(r"^(.+?[:.!?])\s", window)      # cut at first sentence end
    return (m.group(1) if m else " ".join(words[:max_words])).rstrip()


def parse_answer(text: str):
    """Split a real ChatGPT answer into (intro, [(name, desc), ...])."""
    if not text:
        return "Here are some well-regarded options:", []
    # numbered items like  "1. **Name** - description"
    items, first_idx = [], None
    for m in re.finditer(r"(?:^|\n)\s*(\d+)[.)]\s*\*\*(.+?)\*\*\s*[-–:]\s*(.+?)(?=\n\s*\d+[.)]|\n\n|$)", text):
        if first_idx is None:
            first_idx = m.start()
        items.append((m.group(2).strip(), m.group(3).strip().rstrip(".")))
    intro = text[:first_idx].strip() if first_idx is not None else text.strip()
    intro = re.sub(r"\*+", "", intro).strip()
    intro = _cap_intro(intro)
    if not intro:
        intro = "Here are some well-regarded options:"
    return intro, items


def load_clients() -> list[dict]:
    blob = json.loads(CLIENTS_JSON.read_text())
    base_date = blob["date"]
    out = []
    for c in blob["clients"]:
        slug = c["slug"]
        d = json.loads((DATA_DIR / f"{slug}.json").read_text())
        score = d.get("score", c.get("score", 0))
        intro, items = parse_answer(d.get("answers", {}).get("ChatGPT", ""))
        if not items:                      # fall back to the bare competitor names
            items = [(comp["name"], comp.get("desc", "")) for comp in d.get("competitors", [])]
        comps = d.get("competitors") or [{"name": n, "desc": des} for n, des in items]
        # engines: light only those tested AND mentioned (matches generate.js)
        tested = {e["name"]: e["mentioned"] for e in d.get("engines", [])}
        tested_names = [e["name"] for e in d.get("engines", [])] or ["ChatGPT"]
        dots = [{"name": n, "mentioned": tested.get(n) is True} for n in LANDSCAPE]
        on_count = sum(1 for x in dots if x["mentioned"])
        out.append({
            "slug": slug,
            "clientName": c["clientName"],
            "firstName": _first_name(c.get("contactName", "")),
            "cityLine": c.get("cityLine", ""),
            "area": c.get("area", ""),
            "specialty": c.get("specialty", ""),
            "patientQuery": c.get("patientQuery", ""),
            "score": score,
            "intro": intro,
            "items": items[:3],
            "comps": comps,
            "dots": dots,
            "on_count": on_count,
            "tested_names": tested_names,
            "date": d.get("testedAt", base_date),
        })
    return out


# --------------------------------------------------------------------------- #
# Template filling
# --------------------------------------------------------------------------- #
def _fill(tpl_name: str, mapping: dict) -> str:
    out = (TPL / tpl_name).read_text()
    for k, v in mapping.items():
        out = out.replace("{{" + k + "}}", str(v))
    return out


def _verdict(c: dict) -> str:
    if c["on_count"] == 0:
        names = ", ".join(c["tested_names"])
        return (f'Right now, <b style="color:var(--red)">none of these mention you</b>. '
                f'(Live-confirmed on {names} — and with no real web footprint, '
                f'the others have nothing to cite either.)')
    return (f'You appear in <b>{c["on_count"]} of these {len(LANDSCAPE)}</b> tools '
            f'— a start, but still missing the rest.')


def tokens_for(c: dict, durations: dict) -> dict:
    q = c["patientQuery"]
    short = (q[:34] + "…") if len(q) > 35 else q
    score = c["score"]
    bullets = "<br>".join(f'<b>• {_html.escape(n)}</b>' for n, _ in c["items"])
    if not bullets:
        bullets = '<b>• a competitor</b>'
    dots_html = "".join(
        f'<div class="dotbox{" on" if d["mentioned"] else ""}"><div class="d"></div><div class="l">{_html.escape(d["name"])}</div></div>'
        for d in c["dots"]
    )
    return {
        "QUERY_JSON": json.dumps(q),
        "QUERY_HTML": _html.escape(q),
        "QUERY_SHORT_HTML": _html.escape(short),
        "CLIENT_NAME_HTML": _html.escape(c["clientName"]),
        "CITY_LINE_HTML": _html.escape(c["cityLine"]),
        "DATE_HTML": _html.escape(c["date"]),
        "SCORE": score,
        "SCORE_PCT": max(0, min(100, score)),
        "SCORE_VERDICT_HTML": _html.escape("Barely visible to AI" if score < 30 else "Needs work"),
        "INTRO_JSON": json.dumps(c["intro"]),
        "ITEMS_JSON": json.dumps([[n, des] for n, des in c["items"]]),
        "COMP_BULLET_HTML": bullets,
        "ENGINES_DOTS_HTML": dots_html,
        "ENGINES_VERDICT_HTML": _verdict(c),
        "DURATION_MS": int(durations["01_search"] * 1000),
    }


def write_client_scenes(c: dict, durations: dict, dest_dir: Path) -> dict:
    """Render this client's 3 per-client scene HTML files into dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    tok = tokens_for(c, durations)
    paths = {}
    paths["01_search"] = dest_dir / "s1.html"; paths["01_search"].write_text(_fill("s1_search.html", tok))
    paths["02_answer"] = dest_dir / "s2.html"; paths["02_answer"].write_text(_fill("s2_answer.html", tok))
    paths["04_audit"] = dest_dir / "s4.html";  paths["04_audit"].write_text(_fill("s4_audit.html", tok))
    return paths


# --------------------------------------------------------------------------- #
# Playwright capture (one browser reused across all scenes/clients)
# --------------------------------------------------------------------------- #
def capture_scene(browser, html_path: Path, dur: float, out_webm: Path):
    import shutil as _sh
    vdir = out_webm.parent / (out_webm.stem + "_vid")
    vdir.mkdir(parents=True, exist_ok=True)
    for f in vdir.glob("*.webm"):
        f.unlink()
    ctx = browser.new_context(
        viewport={"width": 1920, "height": 1080}, device_scale_factor=1,
        record_video_dir=str(vdir), record_video_size={"width": 1920, "height": 1080},
    )
    page = ctx.new_page()
    page.goto(html_path.as_uri())
    page.wait_for_load_state("networkidle")
    try:
        page.evaluate("document.fonts && document.fonts.ready")
    except Exception:
        pass
    page.wait_for_timeout(int(dur * 1000) + 600)
    src = Path(page.video.path())
    page.close()
    ctx.close()
    _sh.move(str(src), str(out_webm))
    shutil.rmtree(vdir, ignore_errors=True)


def capture_shots(browser, html_path: Path, times: list[float], prefix: Path):
    ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
    page = ctx.new_page()
    page.goto(html_path.as_uri())
    page.wait_for_load_state("networkidle")
    pngs = []
    for t in times:
        page.wait_for_timeout(int(t * 1000))
        png = Path(str(prefix) + f"_t{int(t)}.png")
        page.screenshot(path=str(png))
        pngs.append(png)
    ctx.close()
    return pngs


# --------------------------------------------------------------------------- #
# Shared assets (rendered once)
# --------------------------------------------------------------------------- #
def render_shared(durations: dict):
    """Render the 5 narration mp3s once + the 2 generic scene clips (3, 5)."""
    SHARED.mkdir(parents=True, exist_ok=True)
    # TTS for all 5 scenes
    for key, narr in NARR.items():
        mp3 = SHARED / f"{key}.mp3"
        if not mp3.exists():
            print(f"  tts {key} ({VOICE})…", flush=True)
            durations[key] = tts(narr, mp3)
        else:
            durations[key] = _probe_dur(mp3)
    # generic clips: scene 3 + scene 5
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for key, html in [("03_score", STATIC_SCENE3), ("05_cta", STATIC_SCENE5)]:
            mp4 = SHARED / f"{key}.mp4"
            if mp4.exists() and mp4.stat().st_size > 50_000:
                continue
            print(f"  capture {key}…", flush=True)
            webm = SHARED / f"{key}.webm"
            capture_scene(browser, html, durations[key], webm)
            mux(webm, SHARED / f"{key}.mp3", mp4)
            webm.unlink(missing_ok=True)
        browser.close()


# --------------------------------------------------------------------------- #
# Per-client build
# --------------------------------------------------------------------------- #
def build_one(c: dict, durations: dict, browser, force: bool) -> Path | None:
    out_mp4 = VIDEOS / f"{c['slug']}.mp4"
    if out_mp4.exists() and out_mp4.stat().st_size > 50_000 and not force:
        return None  # already done (resumable)
    cdir = CLIENT_WORK / c["slug"]
    htmls = write_client_scenes(c, durations, cdir)
    clips = []
    # 01 + 02 (per-client) -> 03 (shared) -> 04 (per-client) -> 05 (shared)
    plan = [
        ("01_search", htmls["01_search"], durations["01_search"]),
        ("02_answer", htmls["02_answer"], durations["02_answer"]),
        ("03_score", None, None),
        ("04_audit", htmls["04_audit"], durations["04_audit"]),
        ("05_cta", None, None),
    ]
    for key, h, dur in plan:
        if h is None:                                  # shared clip
            clips.append(SHARED / f"{key}.mp4")
            continue
        webm = cdir / f"{key}.webm"
        capture_scene(browser, h, dur, webm)
        mp4 = cdir / f"{key}.mp4"
        mux(webm, SHARED / f"{key}.mp3", mp4)
        webm.unlink(missing_ok=True)
        clips.append(mp4)
    concat(clips, out_mp4)
    shutil.rmtree(cdir, ignore_errors=True)
    return out_mp4


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="all", choices=["all", "one", "shots"])
    ap.add_argument("slug", nargs="?", help="client slug (for one/shots)")
    ap.add_argument("--force", action="store_true", help="re-render even if mp4 exists")
    ap.add_argument("--limit", type=int, default=0, help="only first N clients (all)")
    ap.add_argument("--start", type=int, default=0, help="skip first N clients (all)")
    args = ap.parse_args()

    VIDEOS.mkdir(parents=True, exist_ok=True)
    CLIENT_WORK.mkdir(parents=True, exist_ok=True)
    durations: dict = {}

    clients = load_clients()
    by_slug = {c["slug"]: c for c in clients}

    if args.cmd == "shots":
        c = by_slug[args.slug]
        render_shared(durations)
        cdir = CLIENT_WORK / c["slug"]
        htmls = write_client_scenes(c, durations, cdir)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for key in ["01_search", "02_answer", "04_audit"]:
                pngs = capture_shots(browser, htmls[key], [3, 7, 11], cdir / f"shot_{key}")
                print(f"[{key}]", *[str(x) for x in pngs])
            browser.close()
        return

    # render shared assets (TTS + generic clips)
    print("Rendering shared assets (narration + generic scenes)…", flush=True)
    render_shared(durations)
    print(f"  scene durations: " + ", ".join(f"{k}={durations[k]:.1f}s" for k in durations), flush=True)

    if args.cmd == "one":
        if args.slug not in by_slug:
            sys.exit(f"unknown slug: {args.slug}\navailable: {', '.join(by_slug)[:200]}…")
        targets = [by_slug[args.slug]]
    else:
        targets = clients[args.start: (args.start + args.limit) if args.limit else None]

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        n_done = n_skip = n_fail = 0
        for i, c in enumerate(targets, 1):
            tag = f"[{i}/{len(targets)}]"
            try:
                res = build_one(c, durations, browser, force=args.force)
                if res is None:
                    n_skip += 1
                    print(f"{tag} skip {c['slug']} (exists)", flush=True)
                else:
                    n_done += 1
                    print(f"{tag} ✓ {c['slug']}  score={c['score']}  "
                          f"{res.stat().st_size/1e6:.2f}MB", flush=True)
            except Exception as e:
                n_fail += 1
                print(f"{tag} ✗ {c['slug']}: {e}", flush=True)
                try:                                    # browser may have died — relaunch
                    browser.close()
                except Exception:
                    pass
                browser = p.chromium.launch(headless=True)
        try:
            browser.close()
        except Exception:
            pass

    print(f"\nDone: {n_done} rendered, {n_skip} skipped, {n_fail} failed "
          f"of {len(targets)}. Output: {VIDEOS_str()}")


def VIDEOS_str() -> str:
    return str(VIDEOS)


if __name__ == "__main__":
    main()
