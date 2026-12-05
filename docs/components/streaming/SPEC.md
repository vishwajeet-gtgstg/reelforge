# STREAM → REELS subsystem SPEC (GTA 6 / PS5) — v1

Mission: after each stream, automatically turn the YouTube VOD into 3–5 vertical,
captioned, titled Shorts — with a human approval gate before anything publishes.
Plus a live-ops layer (OBS control + clip markers) that works while streaming.

## Ownership (build agents: touch ONLY your files)

| Agent | Files |
|---|---|
| A1 vod | `src/reelforge/stream/__init__.py`, `src/reelforge/stream/vod_source.py` |
| A2 highlights | `src/reelforge/stream/groq_chunks.py`, `src/reelforge/stream/highlight_picker.py` |
| A3 digest | `src/reelforge/stream/digest.py`, `src/reelforge/stream/approval.py`, `src/reelforge/stream/thumbnail_card.py` |
| A4 live | `src/reelforge/stream/live_markers.py`, `src/reelforge/stream/obs_remote.mjs`, `docs/runbooks/live-obs.md` |
| A5 driver | `scripts/stream_reels.py`, `scripts/stream_nightly.sh` |
| Integrator | may edit ANY of the above to fix integration breaks |
| Runtime data | `data/stream/` (gitignored runtime dir; create as needed) |

All Python: match repo style (`from __future__ import annotations`, structlog-style
`get_logger("reelforge.stream.x")`, dataclasses, type hints). Python 3.14 venv via
`uv run`. CLI deps (`yt-dlp`) invoked as subprocess via `shutil.which` — do NOT add
deps to pyproject. `httpx`, `numpy`, `PIL` already available.

## Contracts (exact — code to these)

### vod_source.py (A1)
```python
def list_vods(channel: str, limit: int = 15) -> list[dict]
    # yt-dlp -J --flat-playlist --playlist-items 1:N on <channel>/videos (accept full channel URL or @handle or channel id).
    # Returns [{id,title,duration_s,is_live,url}] duration_s int|None, is_live bool.

def download_video(video: str, dest_dir: Path, *, start_s: int|None = None,
                   end_s: int|None = None, max_height: int = 1080) -> Path
    # yt-dlp: -f "bv*[height<=H][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b" --merge-output-format mp4
    # when start_s: --download-sections "*START-END". Ledger data/stream/downloads.jsonl
    # keyed {"key": f"{id}:{start or 'full'}:{end or ''}"} — skip download if file still exists.

def extract_audio(video: Path, out: Path) -> Path
    # ffmpeg -ac 1 -ar 16000 -b:a 32k mp3

def already_processed(vod_id: str) -> bool
def mark_processed(vod_id: str, status: str) -> None   # data/stream/vods.jsonl append {vod_id,status,ts}
```

### groq_chunks.py (A2)
```python
def transcribe_in_chunks(audio: Path, chunk_min: int = 30) -> list[TranscriptSegment]
```
- Split audio with `ffmpeg -f segment -segment_time {chunk_min*60} -c copy` (or re-encode mp3 per segment).
- For each chunk: put into AssetStore (pattern from `scripts/movie_recap_demo.py`:
  build StepContext with registry/tenant_store/asset_store, `ctx.assets.put(path, mime="audio/mpeg")`),
  get ASR provider via `ctx.registry.get(Capability.ASR)` (config already `asr="groq_whisper"`),
  call `.transcribe(asset_ref)` then offset every segment/word by chunk start ms.
- Returns merged, time-sorted `TranscriptSegment` list (with `Word` timings intact).
- Load `.env` at module import exactly like `scripts/movie_recap_demo.py` does.

### highlight_picker.py (A2)
```python
@dataclass
class HighlightClip:
    start_ms: int; end_ms: int; score: float
    why: list[str]; title_hint: str; from_marker: bool = False

def pick_highlights(*, segments: list[TranscriptSegment], energy: list[float],
                    emphasis_ms: list[int], duration_ms: int,
                    markers_ms: list[int] | None = None,
                    target_min_s: int = 20, target_max_s: int = 45,
                    max_clips: int = 5) -> list[HighlightClip]
```
Scoring (deterministic, no LLM here):
1. **Energy**: 1s-window curve normalized 0..1 (input). Slide candidate windows of
   target length; score_energy = mean energy in window; spike density = count of
   `emphasis_ms` in window / window seconds.
2. **Hype lexicon** EN+HI (case-insensitive) over transcript words in window:
   en: no way, wtf, wt f, bro, insane, clutched, dead, oh my god, omg, let's go, gg,
   cracked, actually, wait, run, chase, cop, police, mission failed, he's right there,
   hi: bhaag, mara, gaya, nahi, yaar, kya, mast, maza, goli, police, phod
   score_hype = min(1.0, hits / 12)
3. **Laughter proxy**: >=2 consecutive energy spikes with no words for >=1.5s → +0.15
4. **Markers** (live /clip marks): any marker inside window → score = max(score, 0.95), from_marker=True.
5. total = 0.35*energy + 0.35*spike_density_norm + 0.30*hype + bonuses; clip 0..1.
- Snap start/end to nearest word boundaries (caption cleanliness); enforce
  target_min..target_max; dedupe windows overlapping >30% (keep higher score); min 20s gap between picks.
- title_hint = up to 8 words of the loudest sentence in window.

### digest.py (A3)
```python
def send_digest(clips: list, vod: dict, run_dir: Path) -> bool
```
- Env `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`; if either missing → log + return False (digest is optional).
- ONE `sendMessage` (Markdown): VOD title + for each clip: `#n · score · why[0] · title_hint · file`. NO inline keyboards, NO getUpdates — EVER (a poller owns that bot; getUpdates would break the empire chat agent).
- Also ALWAYS writes `run_dir/REVIEW.md` (human-readable table: clip, start-end, score, why, title_hint, thumbnail path, approval status).

### approval.py (A3)
```python
def read_approvals(run_dir: Path) -> dict          # {"approved": {idx: True}, "titles": {idx: "override"}}
def set_approval(run_dir: Path, indexes: list[int], titles: dict[int, str] | None = None) -> None
```
- State file `run_dir/approvals.json` ({"approved": {...}, "titles": {...}}).

### thumbnail_card.py (A3)
```python
def make_styled_thumbnail(reel_path: Path, out_path: Path, hook_text: str, at_s: float = 1.0) -> Path
```
- ffmpeg frame extract (copy `render.make_thumbnail` behavior) → PIL composite:
  dark gradient bottom third + hook text uppercase via `render.text_png.make_text_png`
  (y_anchor≈0.72, yellow, stroked) pasted over frame. 1080x1920 output.

### live_markers.py (A4)
```python
MARKERS_PATH = Path("data/stream/markers.jsonl")
def add_marker(offset_s: float | None, note: str, source: str) -> None
    # append {"wall_ts": iso-now, "offset_s": offset_s, "note": note, "source": source}
def markers_for(vod_id: str, stream_start_iso: str | None, duration_s: int) -> list[int]  # ms offsets
    # offset_s used directly; else wall_ts - stream_start (clamp 0..duration). Unknown → [].
def cli() -> None   # `python -m reelforge.stream.live_markers clip "note" [offset_s]`
```

### obs_remote.mjs (A4)
Node 18+ CLI, NO npm deps (use global WebSocket from 'undici'? — Node 22 has global WebSocket; check `typeof WebSocket`), obs-websocket v5 protocol (op 0 Hello → identify w/ sha256(auth) if password; call scenes/scene switch/replay-buffer save/markers):
`node obs_remote.mjs status|scene <name>|replay|marker "<note>"|watch`
- `marker` appends to `../data/stream/markers.jsonl` (offset_s = null — post-run mapping uses stream_start).
- `watch` logs SceneTransition events. Graceful "OBS_UNREACHABLE" exit 3 if ws fails.
- `docs/runbooks/live-obs.md`: 10-min setup (OBS 30+, Tools→WebSocket server settings, port 4455, password, how empire drives it, Telegram /clip → future tunnel path note).

### scripts/stream_reels.py (A5 driver) — THE orchestrator
```
uv run python scripts/stream_reels.py --list --channel URL
uv run python scripts/stream_reels.py --video URL_or_ID [--section START-END] \
    [--max-clips 3] [--render] [--digest] [--approve "1,3"] [--publish] [--keep-audio]
```
Flow (each step logs; failures degrade — never crash the whole run on one clip):
1. `list` or direct video → skip if `already_processed(vod_id)` (unless `--force`).
2. download (section if given, else full; 1080p) → `extract_audio`.
3. Energy: put audio in AssetStore → `RMSAudioEvents().analyze(ref)` → energy + emphasis_ms. (Use providers directly, not registry, if simpler: `from reelforge.providers.audio_events_rms import RMSAudioEvents`.)
4. `transcribe_in_chunks(audio)`.
5. Markers: `markers_for(...)` with `--stream-start ISO` arg (else none).
6. `pick_highlights(...)` → top `--max-clips`.
7. Per clip (if `--render`): build manifest for `render.render_reel`:
   - `hook`: {"text": title_hint, "ms_range": [0, min(2500, dur_ms)]}
   - `cta`: {"text": "Follow for GTA 6 daily clips", "ms_range": [dur_ms-2500, dur_ms]}
   - `captions`: transcript segments ∩ window, offset-corrected to clip start,
     each {"start_ms","end_ms","words":[...],"word_times":[[s,e],...]}
   - `visual_effects`: {"progress_bar": true}
   - out: `data/stream/runs/<vod_id>/clip_<n>.mp4`; then `make_styled_thumbnail`.
8. LLM titles via registry LLM (`ctx.registry.get(Capability.LLM)`): for each clip one
   call: system "You write YouTube Shorts metadata for a GTA 6 gaming channel. Given
   transcript context + hook, output JSON {title (<=70c, punchy, Hinglish ok),
   description (1-2 lines), hashtags: [3]}" → parse leniently, fall back to title_hint.
   Store in `data/stream/runs/<vod_id>/clips.json` (all metadata + render paths).
9. `REVIEW.md` + `send_digest` (if `--digest`).
10. `--approve "1,3"` → `set_approval` (also allows `--title "1=New title"` optional).
11. `--publish`: HARD GATE — for each clip require `approved.get(idx)` AND `--publish`
    flag AND file exists; else log "REFUSED (no approval)" and continue. Publish via
    `YouTubePublisher().publish(PublishRequest(...))` — READ `publish/youtube.py` +
    `publish/base.py` + `scripts/run_pipeline.py` for exact construction; privacy
    from env `REELFORGE__STREAM__PRIVACY` default `"unlisted"`; `idempotency_key`
    = f"stream:{vod_id}:{n}". On success write video_id back into clips.json + mark_processed("published").
12. Without `--publish`: mark_processed("rendered").
Exit 0 on flow completion even with per-clip degradation; exit 1 only on total failure (download/energy).

### scripts/stream_nightly.sh (A5)
POSIX sh: `cd` repo, `uv run python scripts/stream_reels.py --channel "$1" --render --digest`, log to `data/stream/nightly.log`. NO cron/launchd install (document usage in header only — installs need user approval).

## e2e success criteria (integrator)
On a PUBLIC GTA 6 stream VOD (`yt-dlp "ytsearch5:GTA 6 stream" --flat-playlist -J`, pick finished broadcast, duration>600s), `--section 600-1200` (720p ok), `--max-clips 2 --render`:
- run completes exit 0; `data/stream/runs/<id>/` contains 2 mp4s each: 1080x1920, 20–45s, has audio stream, faststart; thumbnail jpg/png exists; clips.json + REVIEW.md valid JSON/MD.
- Publish-gate test: `--publish` (no approvals) in subprocess with env `REELFORGE__SAFETY__DRY_RUN=true` → publishes NOTHING, logs REFUSED.
- Re-run same video → skips (already_processed).

## FORBIDDEN (all agents)
- NEVER call Telegram getUpdates (breaks the live n8n poller). sendMessage only, and only in digest.py.
- No new pyproject deps; no cron/launchd/launchAgents installs; no changes outside ownership; no commits/pushes (integrator+human handle git).
- Never print/commit secret VALUES from `.env` (GROQ_KEY etc.). Reelforge is a PUBLIC repo.
- Do not modify config/*.toml, .env, or any existing module. Read-only reuse only.

## Research verdict (Dec 2026, web-verified) — the buy list is ₹0
- **STT**: Groq whisper-large-v3 FREE tier = 20 req/min, 28,800 audio-sec/day (8h), 25MB/file
  → one 3-4h VOD/day fits. Overflow: paid $0.111/audio-hour (~₹9/h) — irrelevant scale.
- **Vision (future thumbnail-QA / smart-crop)**: z.ai **glm-4.6v-flash is FREE** (image+video+text
  input, OpenAI-compatible endpoint) on the existing z.ai account — GLM-4.6V paid is $0.30/$0.90 per 1M.
- **Gemini**: SKIP — free-tier video/limits contested + free tier blocked from India egress (Jul 2026 finding).
- **TwelveLabs**: optional later (free 600-min indexing trial) for semantic search over VODs — not needed v1.
- **Reframe**: center blur-fill (already the repo default) beats paid auto-crop for centered GTA action.

## Read-first (before coding)
`scripts/movie_recap_demo.py`, `scripts/run_pipeline.py`, `src/reelforge/render/ffmpeg_render.py`,
`src/reelforge/render/text_png.py`, `src/reelforge/providers/asr_groq.py`,
`src/reelforge/providers/audio_events_rms.py`, `src/reelforge/publish/youtube.py`,
`src/reelforge/publish/base.py`, `src/reelforge/core/types.py` (TranscriptSegment/Word),
`src/reelforge/agents/base.py` (StepContext).
