# Kre8on Audit-Outreach Pipeline (video → email → WhatsApp)

> Two-repo pipeline. **This file is the canonical runbook.** Last updated 2026-07-19.

## What lives where
| Repo | Role |
|---|---|
| `/Users/gtgstg/kre8on-platform/marketing/audit-template/` | **Data + render.** `clients.json` (prospects), `data/<slug>.json` (AI probe), `template.html` (PDF), `email/email_template.html` (finalized HTML email), `email/render_emails.js` → `email/outbox/<slug>.json`, `email/serve.js` (asset host), `email/send_campaign.js` (standalone Node/Resend sender). |
| `/Users/gtgstg/reelforge/` | **Video + send orchestrator.** `scripts/audit_batch_videos.py` (per-prospect video), `scripts/send_campaign.py` (sends email **via Resend** + WhatsApp via Playwright), `scripts/automate_outreach.py` (outer loop), `scripts/update_clients.py` (one-off pasted-table → clients.json). Reads `clients.json` from the kre8on-platform path above. |

## Email sending (changed 2026-07-19 — Option B)
`reelforge/scripts/send_campaign.py` no longer uses SMTP/attachments. It:
1. Reads the **pre-rendered finalized HTML** from `kre8on-platform/.../email/outbox/<slug>.json` (`{to, from, subject, html, text}`).
2. POSTs it to **Resend** (`https://api.resend.com/emails`) with a real `User-Agent` (Resend sits behind Cloudflare, which 403s `Python-urllib`'s default UA — error 1010).
3. Uses **hosted links** (video/PDF/poster) from the rendered template — no attachments, so no Gmail 25 MB limit.

Creds: `RESEND_API_KEY` + `EMAIL_FROM` are in **`reelforge/.env`** (gitignored). `kre8on.com` is verified on Resend.

## End-to-end run (new prospects)
```bash
# 0) Durable hosting for links MUST be up first (see "Hosting" below).

# 1) Discover/verify prospects → clients.json  (kre8on marketing agent, once deployed)
#    POST /v1/tenants/:id/marketing/prospect {segment, cities, limit}

# 2) Probe AI engines + render PDF/copy + HTML email
cd /Users/gtgstg/kre8on-platform/marketing/audit-template
node collect.js                       # → data/<slug>.json
node generate.js                      # → out/<slug>.{pdf,txt,html}
cd email
node render_emails.js --base-url <DURABLE_URL> --force   # → outbox/<slug>.json

# 3) Render per-prospect videos (reelforge)
cd /Users/gtgstg/reelforge
uv run python scripts/audit_batch_videos.py

# 4) Send (email via Resend + WhatsApp)
uv run python scripts/send_campaign.py --email --whatsapp            # all clients
uv run python scripts/send_campaign.py --email --slug <slug>         # one client
uv run python scripts/send_campaign.py --email --seed you@x.com --limit 3   # QA to yourself

# Or let the outer loop drive it (renders + sends until done):
uv run python scripts/automate_outreach.py --email --whatsapp
```
State of each prospect is tracked in `reelforge/data/outreach_history.json` (`{email: bool, whatsapp: bool}`). `--seed` sends do **not** mark the real prospect done.

## ⚠️ Hosting — the one remaining gap
The rendered emails reference hosted video/poster/PDF URLs. Right now those point at an **ephemeral cloudflared tunnel** (`*.trycloudflare.com`) — the URL changes on every restart, so **every link in every email already sent dies when the tunnel restarts**. Fix before relying on opens:
- **Recommended (low effort):** a **named cloudflared tunnel** on a stable subdomain (e.g. `audit.kre8on.com`) pointing at `serve.js` (port 8799). Add the CNAME at GoDaddy → stable URL forever. Re-render outbox with `--base-url https://audit.kre8on.com`.
- Alternative: object storage (Cloudflare R2 / S3) for the per-prospect assets.

## Known limits / next steps
- **Discovery is still semi-manual.** `update_clients.py` is a pasted-table parser; the kre8on-platform `marketing` agent (discover→verify→export) automates this but is **not yet deployed to prod** (code missing on the box; migration 025 not applied). Deploying it closes the loop into fully-automated "find → video → email".
- Resend free tier ≈ 100/day; raise with a paid plan or a second verified sending subdomain.
- Rotate the Resend key periodically — it was pasted in chat during setup.
