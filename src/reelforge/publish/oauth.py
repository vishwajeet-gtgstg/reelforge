"""YouTube OAuth: resolve stored credentials, refresh them, and run the consent flow.

Tokens live encrypted in the tenant DB (OAuthToken). The consent flow is the standard
Google desktop redirect (opens a browser). Live posting only happens after
`reelforge auth youtube --client-secrets <client_secret.json>` stores a token.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

from reelforge.core.config import Settings
from reelforge.core.errors import AuthRequiredError
from reelforge.core.logging import get_logger
from reelforge.tenant.crypto import decrypt, encrypt
from reelforge.tenant.models import OAuthToken
from reelforge.tenant.store import TenantStore

log = get_logger("reelforge.publish.oauth")

_YT_SCOPES = [
    "https://www.googleapis.com/auth/youtube.force-ssl",  # live chat post + video update
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
_TOKEN_URI = "https://oauth2.googleapis.com/token"


def _yt_client_id() -> str:
    return os.environ.get("REELFORGE__YOUTUBE__CLIENT_ID", "")


def _yt_client_secret() -> str:
    return os.environ.get("REELFORGE__YOUTUBE__CLIENT_SECRET", "")


def credentials_from_token(token: OAuthToken, settings: Settings, tenant_id: str):
    """Build google Credentials from a stored (encrypted) OAuthToken."""
    from google.oauth2.credentials import Credentials

    access = decrypt(token.access_token_enc, master_key=settings.tenant.master_key, tenant_id=tenant_id)
    refresh = decrypt(token.refresh_token_enc, master_key=settings.tenant.master_key, tenant_id=tenant_id)
    creds = Credentials(
        token=access or None, refresh_token=refresh or None,
        client_id=_yt_client_id(), client_secret=_yt_client_secret(),
        token_uri=_TOKEN_URI, scopes=token.scopes or _YT_SCOPES,
    )
    if token.expires_at:
        # google-auth compares expiry to a naive UTC now(); feed it a naive UTC datetime.
        dt = token.expires_at
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        creds.expiry = dt
    return creds


def refresh_and_persist(creds, token: OAuthToken, store: TenantStore, settings: Settings,
                        tenant_id: str) -> None:
    """Refresh expired creds and re-encrypt + persist the token. Raises AuthRequiredError on failure."""
    from google.auth.transport.requests import Request

    if not (creds.refresh_token):
        raise AuthRequiredError("No refresh_token — re-run: reelforge auth youtube ...")
    try:
        creds.refresh(Request())
    except Exception as e:  # noqa: BLE001
        raise AuthRequiredError(f"YouTube token refresh failed: {e}") from e
    token.access_token_enc = encrypt(creds.token or "", master_key=settings.tenant.master_key, tenant_id=tenant_id)
    if creds.refresh_token:
        token.refresh_token_enc = encrypt(creds.refresh_token, master_key=settings.tenant.master_key, tenant_id=tenant_id)
    token.expires_at = creds.expiry
    token.refreshed_at = datetime.now(timezone.utc)
    store.upsert_token(token)
    log.info("oauth.token_refreshed", provider=token.provider, expires_at=token.expires_at)


def run_youtube_consent(client_secrets_path: str, *, port: int = 8080):
    """Desktop OAuth consent flow. Opens a browser, catches the localhost callback,
    exchanges the code, and returns google Credentials.

    (google-auth-oauthlib 1.x removed Flow.run_local_server, so we drive the same flow
    with authorization_url + a localhost http.server + fetch_token.)
    """
    import threading
    import time
    import webbrowser
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_secrets_file(
        client_secrets_path, scopes=_YT_SCOPES, redirect_uri=f"http://localhost:{port}/"
    )
    auth_url, _ = flow.authorization_url(access_type="offline", prompt="consent")
    print("AUTH_URL_FOR_BROWSER:", auth_url, flush=True)
    log.info("oauth.consent_start", url=auth_url[:80] + "…")

    captured: dict = {"code": None}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            code = parse_qs(urlparse(self.path).query).get("code", [None])[0]
            if code:
                captured["code"] = code
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<h1>ReelForge: auth successful</h1><p>You can close this tab.</p>")
            else:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"no code in callback")

        def log_message(self, *args):  # noqa: ARG002
            pass

    server = ThreadingHTTPServer(("localhost", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    webbrowser.open(auth_url)
    deadline = time.time() + 300  # 5-minute window to complete consent
    while captured["code"] is None and time.time() < deadline:
        time.sleep(0.5)
    server.shutdown()
    if not captured["code"]:
        raise RuntimeError("OAuth consent timed out (no code received within 5 minutes)")
    flow.fetch_token(code=captured["code"])
    return flow.credentials
