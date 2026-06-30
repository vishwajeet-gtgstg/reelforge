# Runbook: Public dev URL for Instagram (cloudflared/ngrok)

Instagram fetches the `video_url` **server-side**, so it must be a public HTTPS URL.
In dev, expose the local fileserver through a tunnel.

```bash
# 1) Start the local fileserver (serves data/fileserver_public)
uv run python services/fileserver_svc/main.py 7099 &

# 2) Tunnel it (cloudflared — no install/account needed via the hosted binary)
cloudflared tunnel --url http://127.0.0.1:7099
#   -> gives https://<random>.trycloudflare.com

# 3) Point ReelForge at it
export REELFORGE__FILESERVER__PUBLIC_BASE_URL="https://<random>.trycloudflare.com"
```

Now `AssetStore.signed_url(public=True)` returns a fetchable URL under that base. The
DryRunPublisher/InstagramPublisher preflight `HEAD`s it before the real publish.

Prod: replace with S3/R2 presigned URLs (same interface).
