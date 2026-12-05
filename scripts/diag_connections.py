#!/usr/bin/env python
"""Diagnostic: live-test stored platform credentials (YouTube x2 paths, Instagram).
Prints ONLY non-secret outcomes. Never prints tokens or secrets."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from reelforge.core.config import load_config  # noqa: E402

TOKEN_URI = "https://oauth2.googleapis.com/token"


def test_google(label, *, token, refresh, client_id, client_secret, scopes):
    print(f"\n=== {label} ===")
    if not refresh:
        print("  NO refresh token -> needs re-consent")
        return
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials(token=token or None, refresh_token=refresh,
                        client_id=client_id, client_secret=client_secret,
                        token_uri=TOKEN_URI, scopes=scopes or None)
    try:
        creds.refresh(Request())
        print("  REFRESH: OK (token alive)")
    except Exception as e:  # noqa: BLE001
        print(f"  REFRESH FAILED: {str(e)[:200]}")
        return
    try:
        from googleapiclient.discovery import build
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        items = (yt.channels().list(part="snippet,id", mine=True).execute().get("items") or [])
        if items:
            print(f"  CHANNEL FOUND: '{items[0]['snippet']['title']}' (id={items[0]['id']})")
        else:
            print("  NO CHANNEL for this account (signupRequired situation)")
    except Exception as e:  # noqa: BLE001
        msg = str(e)[:200]
        if "insufficient" in msg.lower():
            print("  channels.list: 403 insufficientPermissions (upload-only scope) — refresh OK, account alive")
        else:
            print(f"  channels.list error: {msg}")


def main():
    settings = load_config()
    root = Path(__file__).resolve().parents[1]

    dpath = root / "data" / "yt_direct_token.json"
    if dpath.exists():
        d = json.loads(dpath.read_text())
        test_google("YouTube DIRECT TOKEN (uploaded 4 videos on 2026-07-21)",
                    token=d.get("token"), refresh=d.get("refresh_token"),
                    client_id=d.get("client_id") or "", client_secret=d.get("client_secret") or "",
                    scopes=d.get("scopes"))
    else:
        print("\n=== YouTube DIRECT TOKEN: missing ===")

    from reelforge.tenant.crypto import decrypt
    from reelforge.tenant.store import get_tenant_store

    store = get_tenant_store(settings)
    conns = store.list_connections("self")
    mk = settings.tenant.master_key

    yt_act = [c for c in conns if c.platform == "youtube"
              and getattr(c.status, "value", str(c.status)) == "active"]
    print(f"\n=== YouTube DB: {len(yt_act)} ACTIVE connection(s) ===")
    ytcid = getattr(getattr(settings, "youtube", None), "client_id", "") or ""
    ytcsec = getattr(getattr(settings, "youtube", None), "client_secret", "") or ""
    for c in yt_act[:3]:
        tok = store.get_token(c.oauth_token_id) if c.oauth_token_id else None
        if not tok or not tok.refresh_token_enc:
            print(f"  conn {c.conn_id[:14]}…: no refresh token stored")
            continue
        try:
            rf = decrypt(tok.refresh_token_enc, master_key=mk, tenant_id="self")
            at = decrypt(tok.access_token_enc, master_key=mk, tenant_id="self") if tok.access_token_enc else ""
        except Exception as e:  # noqa: BLE001
            print(f"  conn {c.conn_id[:14]}…: decrypt failed: {e}")
            continue
        test_google(f"YouTube DB TOKEN (conn {c.conn_id[:14]}…)",
                    token=at or None, refresh=rf, client_id=ytcid, client_secret=ytcsec,
                    scopes=tok.scopes)

    ig_act = [c for c in conns if c.platform == "instagram"
              and getattr(c.status, "value", str(c.status)) == "active"]
    print(f"\n=== Instagram DB: {len(ig_act)} ACTIVE connection(s) ===")
    import httpx

    for c in ig_act[:3]:
        print(f"  conn {c.conn_id[:14]}… app_review_state={c.app_review_state}")
        tok = store.get_token(c.oauth_token_id) if c.oauth_token_id else None
        if not tok or not tok.access_token_enc:
            print("    no stored access token")
            continue
        try:
            at = decrypt(tok.access_token_enc, master_key=mk, tenant_id="self")
        except Exception as e:  # noqa: BLE001
            print(f"    decrypt failed: {e}")
            continue
        try:
            r = httpx.get("https://graph.facebook.com/v21.0/me",
                          params={"fields": "id,name,username", "access_token": at}, timeout=30)
            body = r.json()
            if r.status_code == 200 and "id" in body:
                print(f"    TOKEN ALIVE: ig-user={body.get('id')} name={body.get('name')}")
            else:
                err = body.get("error") or {}
                print(f"    TOKEN DEAD: {err.get('code')} {str(err.get('message'))[:140]}")
        except Exception as e:  # noqa: BLE001
            print(f"    graph call failed: {str(e)[:140]}")

    print("\nDIAG DONE")


if __name__ == "__main__":
    main()
