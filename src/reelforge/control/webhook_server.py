"""Stdlib HTTP webhook receiver: POST /webhooks/{provider} -> verify -> resume.

No external deps (uses http.server). Runs alongside the A2A server or standalone. The
provider verifier register maps provider-name -> ``(headers, body) -> bool``; in the real
deployment it's wired from the live adapters' ``verify_webhook`` (fal ED25519 vs JWKS;
Replicate unsigned -> reject). Until the G2/G3 adapters' real HTTP lands, unsigned callers
are rejected (skeleton adapters raise on verify -> 401).
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from reelforge.control.webhooks import WebhookFacilitator, receive
from reelforge.core.logging import get_logger

log = get_logger("reelforge.webhooks.server")


def serve_webhooks(facilitator: WebhookFacilitator, *,
                   register: dict[str, Callable[[dict[str, str], bytes], bool]],
                   host: str = "127.0.0.1", port: int = 7097) -> None:
    def handle(provider: str, headers: dict[str, str], body: bytes) -> dict:
        return receive(provider, headers, body, register=register, facilitator=facilitator)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            parts = self.path.strip("/").split("/")
            if len(parts) < 2 or parts[0] != "webhooks":
                self._respond(404, {"ok": False, "detail": "not found"})
                return
            provider = parts[1]
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length else b""
            headers = {k.lower(): v for k, v in self.headers.items()}
            result = handle(provider, headers, body)
            self._respond(result.get("status", 200), result)

        def _respond(self, code: int, payload: dict) -> None:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def log_message(self, fmt, *args):  # noqa: ARG002,N802
            pass

    log.info("webhooks.serve", host=host, port=port, providers=list(register))
    ThreadingHTTPServer((host, port), Handler).serve_forever()
