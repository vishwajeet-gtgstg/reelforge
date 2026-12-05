# Live ops runbook — OBS + empire steering (GTA 6 / PS5)

10-minute setup that gives the empire real-time control of your stream.

## Why OBS
PS5-native streaming has no API. With a capture card into OBS on the Mac, the
obs-websocket server exposes scenes, replay buffer, and anything else — which is
what `src/reelforge/stream/obs_remote.mjs` drives.

## Setup
1. OBS 30+ → **Settings → Stream** (YouTube stream key) or use the YouTube integration.
2. **Tools → WebSocket Server Settings**: enable, port `4455`, set a password,
   enable "System Restart" prompt OFF if you want unattended restarts.
3. Scenes to create: `GAME` (capture full), `BRB` (facecam + "back in 5"), `END` (thanks + follow CTA).
4. Optional: **Settings → Output → Replay Buffer** ON (30s) for instant replays.
5. Test:
   ```sh
   OBS_WS_PASSWORD=xxx node src/reelforge/stream/obs_remote.mjs status
   OBS_WS_PASSWORD=xxx node src/reelforge/stream/obs_remote.mjs scene "BRB"
   OBS_WS_PASSWORD=xxx node src/reelforge/stream/obs_remote.mjs marker "insane chase"
   node src/reelforge/stream/obs_remote.mjs watch   # tail live events
   ```

## Markers → clips
`marker "<note>"` appends a wall-clock line to `data/stream/markers.jsonl`. After the
stream ends, run the pipeline with `--stream-start <ISO>` (the VOD's actualStartTime)
and every marker becomes a guaranteed highlight (`pick_highlights` scores marker
windows ≥ 0.95). Without a stream start, mark explicit offsets instead:
`uv run python -m reelforge.stream.live_markers clip "note" <offset_s>`.

## During the stream (manual, phone-in-hand v1)
- Mark moments: OBS hotkey wired to `obs_remote.mjs marker` (OBS → Settings → Hotkeys
  → run a script: use the "Run script" via Stream Deck or a tiny .command file), or
  from the Mac: `node .../obs_remote.mjs marker "what happened"`.
- Instant replay on hype: `... replay` (needs replay buffer ON).

## Post-stream
```sh
./scripts/stream_nightly.sh "@yourhandle"          # render + digest
uv run python scripts/stream_reels.py --video <id> --approve "1,2"
uv run python scripts/stream_reels.py --video <id> --publish
```

## Future (not built yet — needs the durable tunnel up during streams)
Telegram `/clip <note>` → n8n chat dispatch → POST to the Mac's tunnel URL →
`live_markers.add_marker`. The Mac listener + tunnel wiring is a follow-up unit;
v1 markers come from OBS hotkeys / CLI as above.
