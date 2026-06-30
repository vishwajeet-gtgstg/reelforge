# Runbook: Full run — setup → real processing → real publishing → learning

Run from `/Users/gtgstg/reelforge`. Dry-run is the default; nothing real happens until you
flip the safety flags (`REELFORGE__SAFETY__DRY_RUN=false` + `AUTO_PUBLISH=true`).

## A. One-time setup
```bash
cp .env.example .env            # set REELFORGE__TENANT__MASTER_KEY (used to encrypt OAuth tokens)
uv sync --extra dev
uv run reelforge bootstrap --self
uv run pytest -q                # 56 passed, 1 skipped
```

## B. Dry-run sanity (no creds, ~30s)
```bash
uv run reelforge job create --source tests/golden/sample_speech.mp4 --dry-run
```

## C. Real processing on your video (publishing stays dry)
```bash
cp /path/to/your.mp4 tests/golden/myvideo.mp4
REELFORGE_PROFILE=local uv run reelforge job create --source tests/golden/myvideo.mp4
```
Optional real stages:
- **Diarization** (multi-speaker): accept terms at
  https://huggingface.co/pyannote/speaker-diarization-community-1, then set `HF_TOKEN` in `.env`.
- **LLM** (hooks/titles/virality): Ollama local (`brew install ollama && ollama pull qwen2.5:7b`,
  no .env change) **or** Groq free tier (`REELFORGE__PROVIDERS__LLM__BASE_URL/MODEL/API_KEY`).
- View the rendered reel: `reelforge job show <id>` → asset is under `data/assets/self/<h[:2]>/<h>`.

## D. Publish for REAL
Requires: auth'd connection + `DRY_RUN=false` + `AUTO_PUBLISH=true` + `--auto-publish`.

### YouTube
1. Google Cloud: enable YouTube Data API v3 + YouTube Analytics API; consent screen w/
   `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`; create OAuth Desktop client.
2. `.env`: `REELFORGE__YOUTUBE__CLIENT_ID` + `REELFORGE__YOUTUBE__CLIENT_SECRET`.
3. `uv run reelforge auth youtube --client-secrets /path/to/client_secret.json`
4. Upload:
```bash
REELFORGE_PROFILE=local REELFORGE__SAFETY__DRY_RUN=false REELFORGE__SAFETY__AUTO_PUBLISH=true \
uv run reelforge job create --source tests/golden/myvideo.mp4 --auto-publish
```

### Instagram (needs Meta App Review first — weeks)
1. IG Business/Creator + FB Page; Meta app with `instagram_content_publish` (Advanced Access).
2. Get a long-lived Page token + ig-user-id (Graph API Explorer).
3. `uv run reelforge auth instagram --token <page_token> --ig-user-id <id> --approved`
4. IG needs a PUBLIC https video_url:
```bash
uv run python services/fileserver_svc/main.py 7099 &
cloudflared tunnel --url http://127.0.0.1:7099   # set REELFORGE__FILESERVER__PUBLIC_BASE_URL to it
```
Then the same `--auto-publish` command; the selector routes IG to the real publisher once approved.

SafetyGate runs before every real post (duplicate/cadence/min-gap/banned-text). Tune in
`config/local.toml` `[safety]`.

## E. Retention learning loop (after publishing; real data needs ~24–72h + OAuth)
```bash
uv run reelforge retention-learn --job <job_id>
```
Real `audienceWatchRatio` curve when YouTube OAuth is present; synthetic otherwise. Learned
profile persists and biases the next `job create`.

## F. (Optional) Serve agents as real A2A processes
```bash
uv sync --extra serve
uv run reelforge serve orchestrator --port 7000 &
curl -s http://localhost:7000/.well-known/agent-card.json | jq .
```

## G. Resume anytime
The repo is the spec: `cat AGENTS.md` (manifest) → `cat BUILD_BOARD.md` (status) → the
`reelforge:resume` skill. Works on a fresh laptop after `uv sync --extra dev`.
