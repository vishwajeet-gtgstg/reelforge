#!/bin/bash
# nightly_harvest.sh — 13:35 IST daily (post YouTube quota reset):
# take the latest stream VOD, cut 3 FRESH clips (posted_ranges dedupe guarantees
# no repeats), render with captions, publish PUBLIC to YouTube + Instagram.
cd /Users/gtgstg/reelforge || exit 1
VOD=$(python3 -c "import json;print(json.load(open('data/stream/last_live.json'))['video_id'])" 2>/dev/null)
[ -z "$VOD" ] && { echo "$(date '+%F %T') no last_live VOD — skip" >> data/stream/nightly.log; exit 0; }
D=$(date +%m%d)
echo "=== $(date '+%F %T') harvest_$D vod=$VOD ===" >> data/stream/nightly.log
REELFORGE__STREAM__PRIVACY=public REELFORGE__STREAM__ALSO_IG=1 \
  uv run python scripts/stream_reels.py --video "https://youtube.com/watch?v=$VOD" \
  --run-subdir "harvest_$D" --max-clips 3 --render --auto-approve --publish --vod-seo \
  >> data/stream/nightly.log 2>&1
echo "=== $(date '+%F %T') done rc=$? ===" >> data/stream/nightly.log
