#!/bin/sh
# Resumable, crash-robust driver for the per-client audit videos.
# Runs EACH remaining client as its own `uv run ... one <slug>` subprocess so a
# transient Playwright driver crash (the EPIPE that killed the original `all` run)
# only loses that single client — which is then retried once. Recomputes the
# remaining set at start, so re-running this script just picks up where it left off.
# POSIX sh (no bash-isms: no mapfile/arrays) so it runs under macOS /bin/sh.
cd /Users/gtgstg/reelforge || exit 1

VIDEOS=data/audit_campaign/videos
LOG=/tmp/audit_batch.log
SLUGS_FILE=/tmp/audit_remaining_slugs.txt

# ---- compute remaining slugs (clients with no valid >50KB mp4) ----
uv run python - <<'PY' >"$SLUGS_FILE"
import json
from pathlib import Path
KRE8ON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template")
V = Path("/Users/gtgstg/reelforge/data/audit_campaign/videos")
blob = json.load(open(KRE8ON / "clients.json"))
slugs = [c["slug"] for c in blob["clients"]]
done = {p.stem for p in V.glob("*.mp4") if p.stat().st_size > 50_000}
for s in slugs:
    if s not in done:
        print(s)
PY

N=$(wc -l <"$SLUGS_FILE" | tr -d ' ')
{
  echo ""
  echo "=== RESUME $(date '+%F %T')  remaining=$N ==="
} >>"$LOG"
echo "Resuming: $N clients remaining"

i=0; ok=0; retried=0; failed=0
# Read the slug list on FD 3 so the loop body's commands (uv/python) cannot drain
# the slug file via inherited stdin — that corruption caused OK/FAIL alternation.
while IFS= read -r slug <&3; do
  [ -z "$slug" ] && continue
  i=$((i+1))
  tag="[$i/$N] $slug"
  # attempt 1   (</dev/null guarantees the subprocess never reads the slug file)
  if uv run python scripts/audit_batch_videos.py one "$slug" </dev/null >>"$LOG" 2>&1; then
    sz=$(stat -f%z "$VIDEOS/$slug.mp4" 2>/dev/null || echo 0)
    if [ "$sz" -gt 50000 ]; then
      ok=$((ok+1)); echo "$tag  OK ($((sz/1000000)).$(( (sz%1000000)/100000 ))MB)" | tee -a "$LOG"
      continue
    fi
  fi
  # attempt 2 (fresh process / fresh browser driver)
  retried=$((retried+1))
  echo "$tag  retry after failure" | tee -a "$LOG"
  if uv run python scripts/audit_batch_videos.py one "$slug" </dev/null >>"$LOG" 2>&1; then
    sz=$(stat -f%z "$VIDEOS/$slug.mp4" 2>/dev/null || echo 0)
    if [ "$sz" -gt 50000 ]; then
      ok=$((ok+1)); echo "$tag  OK on retry" | tee -a "$LOG"
      continue
    fi
  fi
  failed=$((failed+1)); echo "$tag  FAILED (needs review)" | tee -a "$LOG"
done 3<"$SLUGS_FILE"

{
  echo ""
  echo "=== DONE $(date '+%F %T')  ok=$ok retried=$retried failed=$failed of $N ==="
} | tee -a "$LOG"
echo "Total videos now: $(ls "$VIDEOS"/*.mp4 2>/dev/null | wc -l | tr -d ' ')/101"
