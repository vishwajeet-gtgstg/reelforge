#!/bin/sh
# stream_nightly.sh — render the newest unprocessed stream VOD into Shorts + Telegram digest.
# Usage:   ./scripts/stream_nightly.sh "@yourhandle"
# No cron/launchd is installed by this repo — schedule it yourself if you want it
# automatic (needs explicit user approval per empire policy), e.g. a nightly cron line.
cd "$(dirname "$0")/.." || exit 1
mkdir -p data/stream
CHANNEL="${1:?usage: stream_nightly.sh <channel-url-or-handle>}"
echo "=== $(date -u +%FT%TZ) stream_nightly $CHANNEL ==="
exec uv run python scripts/stream_reels.py --channel "$CHANNEL" --render --digest --vod-seo
