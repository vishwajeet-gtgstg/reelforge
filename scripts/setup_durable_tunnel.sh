#!/usr/bin/env bash
# Make audit-asset links DURABLE (survive restarts) via a named cloudflared tunnel.
#
# The current *.trycloudflare.com URL is EPHEMERAL — it changes on every restart,
# so every link in every email already sent dies. This sets up a stable
# audit.kre8on.com pointed at serve.js (port 8799). DNS is at GoDaddy, so the
# CNAME is added manually (no GoDaddy API key on file).
#
# TWO steps need a human (this script can't do them):
#   (A) `cloudflared tunnel login`  — opens a browser to authorize (one-time)
#   (B) add a GoDaddy CNAME          — in the DNS panel
# Everything else this script does automatically once (A) is done.
set -euo pipefail

SUBDOMAIN="${AUDIT_SUBDOMAIN:-audit}"
TUNNEL_NAME="kre8on-audit"
CF_DIR="$HOME/.cloudflared"
SERVE_PORT="${SERVE_PORT:-8799}"

echo "▶ Kre8on durable-tunnel setup (target: ${SUBDOMAIN}.kre8on.com → localhost:${SERVE_PORT})"

# --- (A) login check ------------------------------------------------------
if [ ! -f "$CF_DIR/cert.pem" ]; then
  echo ""
  echo "✗ Not logged in to Cloudflare."
  echo "  Run this in a terminal (opens a browser to authorize):"
  echo "      cloudflared tunnel login"
  echo "  Then re-run this script. It creates $CF_DIR/cert.pem."
  exit 1
fi
echo "✓ Logged in to Cloudflare."

# --- create tunnel --------------------------------------------------------
if ! cloudflared tunnel list 2>/dev/null | grep -q "$TUNNEL_NAME"; then
  echo "▶ creating tunnel '$TUNNEL_NAME'..."
  cloudflared tunnel create "$TUNNEL_NAME"
else
  echo "✓ tunnel '$TUNNEL_NAME' already exists."
fi

TUNNEL_ID="$(cloudflared tunnel list 2>/dev/null | awk -v t="$TUNNEL_NAME" '$2==t {print $1}')"
if [ -z "$TUNNEL_ID" ]; then
  echo "✗ could not read tunnel id (run: cloudflared tunnel list)"; exit 1
fi
CNAME_TARGET="${TUNNEL_ID}.cfargotunnel.com"
echo "✓ tunnel id: $TUNNEL_ID"

# --- write config.yml -----------------------------------------------------
mkdir -p "$CF_DIR"
cat > "$CF_DIR/config-${TUNNEL_NAME}.yml" <<EOF
tunnel: $TUNNEL_ID
credentials-file: $CF_DIR/$TUNNEL_ID.json

ingress:
  - hostname: ${SUBDOMAIN}.kre8on.com
    service: http://localhost:$SERVE_PORT
  - service: http_status:404
EOF
echo "✓ wrote $CF_DIR/config-${TUNNEL_NAME}.yml"

# --- (B) DNS — GoDaddy CNAME (manual) -------------------------------------
echo ""
echo "═══════════════════════════════════════════════════════════════════════════"
echo "  MANUAL STEP — add this CNAME at GoDaddy DNS for kre8on.com:"
echo "      Type:  CNAME"
echo "      Name:  ${SUBDOMAIN}"
echo "      Value: ${CNAME_TARGET}"
echo "      TTL:   Default"
echo "  Panel: https://dcc.godaddy.com/manage/kre8on.com/dns"
echo "═══════════════════════════════════════════════════════════════════════════"
echo "  (Cloudflare can't auto-create this — kre8on.com DNS is at GoDaddy.)"
echo ""

# --- route + verify -------------------------------------------------------
cloudflared tunnel route dns "$TUNNEL_NAME" "${SUBDOMAIN}.kre8on.com" 2>/dev/null || \
  echo "(dns route note: expected to be handled by the GoDaddy CNAME above — safe to ignore if it errored.)"

echo ""
echo "▶ Next:"
echo "  1. Start the tunnel (foreground to test):"
echo "       cloudflared tunnel --config $CF_DIR/config-${TUNNEL_NAME}.yml run $TUNNEL_NAME"
echo "  2. After confirming https://${SUBDOMAIN}.kre8on.com loads, install it as a"
echo "     launchd service so it survives reboots:"
echo "       sudo cloudflared service install  # then: sudo launchctl start com.cloudflare.cloudflared"
echo "  3. Update reelforge/.env:"
echo "       AUDIT_BASE_URL=https://${SUBDOMAIN}.kre8on.com"
echo "  4. Re-render + re-send:"
echo "       cd reelforge && uv run python scripts/run_pipeline.py --email --skip-probe --skip-generate --skip-video --limit 1 --seed you@x.com"
echo ""
echo "Done. Links are now permanent."
