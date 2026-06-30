"""Local static file server over data/fileserver_public.

Purpose: give Instagram (and dry-run payloads) a fetchable base URL. In dev, run
this behind cloudflared/ngrok so Meta can reach it from outside. In prod, replace
with S3/R2 presigned URLs (same AssetStore interface).

Run:
    uv run python services/fileserver_svc/main.py
"""

from __future__ import annotations

import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler


def main(port: int = 7099, directory: str = "./data/fileserver_public") -> None:
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    handler = partial(SimpleHTTPRequestHandler, directory=str(d))
    print(f"fileserver serving {d} on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 7099
    main(port)
