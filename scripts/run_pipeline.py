#!/usr/bin/env python3
"""Kre8on audit-outreach — END-TO-END orchestrator.

Chains every stage from prospect list → personalized video + audit email in the
recipient's inbox, in one command. Each stage is idempotent (skips work already
done) and resumable, so re-runs are cheap and safe.

  clients.json → probe (collect.js) → PDF+copy (generate.js)
               → HTML email (render_emails.js) → video (audit_batch_videos.py)
               → send email via Resend (+ WhatsApp) via send_campaign.py

Two repos: data+render live in kre8on-platform; video+send live here (reelforge).

Usage:
  # Full E2E for the first 20 prospects (email only):
  uv run python scripts/run_pipeline.py --email --limit 20

  # One prospect end-to-end:
  uv run python scripts/run_pipeline.py --email --slug apex-physiotherapy-sports-rehab

  # QA the whole chain to your own inbox (does NOT mark prospects sent):
  uv run python scripts/run_pipeline.py --email --seed you@example.com --limit 3

  # Just re-render outbox + send (skip the expensive probe/generate/video):
  uv run python scripts/run_pipeline.py --email --skip-probe --skip-generate --skip-video --limit 20

Assets are served from AUDIT_BASE_URL (set in .env). If it's a *.trycloudflare.com
URL the orchestrator warns — links die on tunnel restart. Run
`scripts/setup_durable_tunnel.sh` once to make it permanent.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

KRE8ON = Path(os.environ.get("KRE8ON_AUDIT_DIR", "/Users/gtgstg/kre8on-platform/marketing/audit-template"))
EMAIL_DIR = KRE8ON / "email"
BASE_URL = (os.environ.get("AUDIT_BASE_URL") or "").rstrip("/")


def banner(msg: str) -> None:
    print(f"\n{'=' * 72}\n  {msg}\n{'=' * 72}", flush=True)


def run(cmd: list[str], cwd: Path, dry: bool, check: bool = True) -> int:
    printable = " ".join(cmd)
    print(f"$ {printable}", flush=True)
    if dry:
        return 0
    rc = subprocess.call(cmd, cwd=str(cwd))
    if check and rc != 0:
        print(f"✗ stage failed (exit {rc}): {printable}", file=sys.stderr)
        sys.exit(rc)
    return rc


def preflight(dry: bool) -> None:
    banner("PREFLIGHT")
    if not (KRE8ON / "clients.json").exists():
        sys.exit(f"✗ clients.json not found at {KRE8ON}/clients.json")
    if not BASE_URL:
        sys.exit("✗ AUDIT_BASE_URL not set — put it in reelforge/.env (or export it).")
    if "trycloudflare.com" in BASE_URL:
        print(f"⚠  AUDIT_BASE_URL is an EPHEMERAL tunnel ({BASE_URL}).\n   Links in sent emails will die when the tunnel restarts. Run setup_durable_tunnel.sh to fix.")
    # serving alive? (soft check — can be unreachable from sandboxes even when the
    # public tunnel is fine; treat as a warning, never a hard failure)
    try:
        with urllib.request.urlopen(BASE_URL, timeout=8) as r:
            ok = r.status < 500
    except Exception:
        ok = False
    print(f"   host {BASE_URL}: {'UP ✓' if ok else 'UNREACHABLE from here ⚠ (verify in a browser; sandbox egress may be limited)'}")
    if not os.environ.get("RESEND_API_KEY"):
        print("   ⚠ RESEND_API_KEY not set — email stage will fail.")
    else:
        print("   RESEND_API_KEY: set ✓")
    if dry:
        print("   (dry-run: stages will only print)")


def main() -> None:
    ap = argparse.ArgumentParser(description="Kre8on audit-outreach E2E pipeline")
    ap.add_argument("--email", action="store_true")
    ap.add_argument("--whatsapp", action="store_true")
    ap.add_argument("--slug", help="Process a single client slug")
    ap.add_argument("--limit", type=int, default=0, help="Only the first N clients (send stage)")
    ap.add_argument("--seed", help="Send ALL emails to THIS address (QA; does not mark sent)")
    ap.add_argument("--skip-probe", action="store_true")
    ap.add_argument("--skip-generate", action="store_true")
    ap.add_argument("--skip-render", action="store_true")
    ap.add_argument("--skip-video", action="store_true")
    ap.add_argument("--skip-send", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not args.dry_run and not args.email and not args.whatsapp:
        sys.exit("specify --email and/or --whatsapp (or --dry-run)")

    dry = args.dry_run
    node = ["node"]

    preflight(dry)

    # 1) probe (AI visibility) — data/<slug>.json
    if args.skip_probe:
        banner("PROBE — skipped")
    else:
        banner("PROBE — node collect.js")
        run(node + ["collect.js"], KRE8ON, dry)

    # 2) generate PDF + copy — out/<slug>.{pdf,txt,html}
    if args.skip_generate:
        banner("GENERATE — skipped")
    else:
        banner("GENERATE — node generate.js (resumes; skips existing PDFs)")
        run(node + ["generate.js"], KRE8ON, dry)

    # 3) render finalized HTML email — email/outbox/<slug>.json
    if args.skip_render:
        banner("RENDER — skipped")
    else:
        banner(f"RENDER — node render_emails.js --base-url {BASE_URL} --force")
        run(node + ["render_emails.js", "--base-url", BASE_URL, "--force"], EMAIL_DIR, dry)

    # 4) per-prospect video — reelforge/data/audit_campaign/videos/<slug>.mp4
    if args.skip_video:
        banner("VIDEO — skipped")
    else:
        banner("VIDEO — uv run scripts/audit_batch_videos.py (renders missing)")
        run(["uv", "run", "python", "scripts/audit_batch_videos.py"], ROOT, dry, check=False)

    # 5) send email (Resend) + WhatsApp
    if args.skip_send:
        banner("SEND — skipped")
        return
    if not args.email and not args.whatsapp:
        return
    banner("SEND — uv run scripts/send_campaign.py")
    send_cmd = ["uv", "run", "python", "scripts/send_campaign.py"]
    if args.email:
        send_cmd.append("--email")
    if args.whatsapp:
        send_cmd.append("--whatsapp")
    if args.dry_run:
        send_cmd.append("--dry-run")
    if args.seed:
        send_cmd += ["--seed", args.seed]
    if args.slug:
        send_cmd += ["--slug", args.slug]
    elif args.limit and args.limit > 0:
        send_cmd += ["--limit", str(args.limit)]
    run(send_cmd, ROOT, dry, check=False)
    banner("DONE")


if __name__ == "__main__":
    main()
