#!/bin/sh
# Rebuild the audit campaign videos with the updated voice quality.
# 1. Clears the shared narration audio/video cache.
# 2. Backs up existing completed videos to videos_backup_robotic.
# 3. Triggers run_audit_batch_remaining.sh to regenerate all videos.

cd /Users/gtgstg/reelforge || exit 1

SHARED_DIR="data/audit_campaign/_batch_work/shared"
VIDEOS_DIR="data/audit_campaign/videos"
BACKUP_DIR="data/audit_campaign/videos_backup_robotic"

echo "=== CAMPAIGN REBUILD START ==="

# 1. Clear shared narration cache
if [ -d "$SHARED_DIR" ]; then
    echo "Clearing shared narration cache at $SHARED_DIR..."
    rm -rf "$SHARED_DIR"/*
fi

# 2. Back up existing videos
if [ -d "$VIDEOS_DIR" ]; then
    # Only back up if there are actually mp4 files to move
    MP4_COUNT=$(find "$VIDEOS_DIR" -name "*.mp4" | wc -l | tr -d ' ')
    if [ "$MP4_COUNT" -gt 0 ]; then
        echo "Found $MP4_COUNT existing videos. Backing them up to $BACKUP_DIR..."
        mkdir -p "$BACKUP_DIR"
        mv "$VIDEOS_DIR"/*.mp4 "$BACKUP_DIR"/
    else
        echo "No existing videos to back up in $VIDEOS_DIR."
    fi
fi

# Make sure videos dir exists
mkdir -p "$VIDEOS_DIR"

# 3. Run the batch build script
echo "Starting campaign rebuild via run_audit_batch_remaining.sh..."
chmod +x scripts/run_audit_batch_remaining.sh
./scripts/run_audit_batch_remaining.sh

echo "=== CAMPAIGN REBUILD FINISHED ==="
