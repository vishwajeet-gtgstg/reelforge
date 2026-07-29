#!/usr/bin/env python3
"""Campaign Outreach Automation via WhatsApp and Email.

Automates sending the Visibility Audit PDF + MP4 Video + customized message/subject
for each client, using:
  1. Resend API for emails (finalized HTML template from outbox/<slug>.json,
     hosted video/PDF links — no SMTP, no attachments, no Gmail size limits).
  2. Playwright (Web WhatsApp) for WhatsApp messages.

Allows first scanning QR code once to login, saving session cache under data/whatsapp_session/.
"""
from __future__ import annotations

import argparse
import email
import json
import os
import smtplib
import sys
import time
import urllib.error
import urllib.request
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from dotenv import load_dotenv

# Load repo level .env
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

KRE8ON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template")
OUT_DIR = KRE8ON / "out"
CLIENTS_JSON = KRE8ON / "clients.json"
SESSION_DIR = ROOT / "data" / "whatsapp_session"
HISTORY_FILE = ROOT / "data" / "outreach_history.json"
OUTBOX_DIR = KRE8ON / "email" / "outbox"  # finalized HTML emails rendered by render_emails.js
RESEND_URL = "https://api.resend.com/emails"


def load_history() -> dict[str, dict[str, bool]]:
    if not HISTORY_FILE.exists():
        return {}
    try:
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def save_history(history: dict[str, dict[str, bool]]):
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(HISTORY_FILE, "w") as f:
            json.dump(history, f, indent=2)
    except Exception as e:
        print(f"Warning: Failed to save outreach history: {e}")


# --------------------------------------------------------------------------- #
# Message parsing
# --------------------------------------------------------------------------- #
def parse_messages_file(slug: str) -> dict[str, str]:
    """Parse the generated outreach txt file containing WhatsApp & Email copy."""
    txt_path = OUT_DIR / f"{slug}.txt"
    if not txt_path.exists():
        raise FileNotFoundError(f"Outreach text file not found: {txt_path}")
    
    content = txt_path.read_text()
    content = content.replace("\r\n", "\n") # Normalize line endings
    
    lines = content.split("\n")
    
    wa_lines = []
    email_subject = ""
    email_body_lines = []
    
    state = None # "whatsapp" or "email"
    
    for line in lines:
        if "WHATSAPP / TEXT MESSAGE" in line:
            state = "whatsapp"
            continue
        elif "EMAIL  —" in line:
            state = "email"
            continue
            
        # Skip horizontal dividers
        if line.startswith("==="):
            continue
            
        if state == "whatsapp":
            wa_lines.append(line)
        elif state == "email":
            if line.strip().startswith("Subject:"):
                email_subject = line.replace("Subject:", "").strip()
            else:
                email_body_lines.append(line)
                
    wa_body = "\n".join(wa_lines).strip()
    email_body = "\n".join(email_body_lines).strip()
    
    return {
        "whatsapp_body": wa_body,
        "email_subject": email_subject,
        "email_body": email_body
    }

import re


# --------------------------------------------------------------------------- #
# Resend Email Sender (finalized HTML template + hosted links)
# --------------------------------------------------------------------------- #
def send_email_via_resend(slug: str, to_override: str | None = None) -> str:
    """Send the pre-rendered, finalized HTML email (outbox/<slug>.json) via Resend.

    Uses the HTML rendered by render_emails.js (evidence panel + big video card
    + PDF card + CAN-SPAM footer) with hosted links — no SMTP, no attachments,
    so no Gmail 25 MB limit. `to_override` is used by --seed for QA-to-self.
    Returns the Resend message id.
    """
    outbox_path = OUTBOX_DIR / f"{slug}.json"
    if not outbox_path.exists():
        raise FileNotFoundError(
            f"Rendered email not found: {outbox_path} — run "
            "`node render_emails.js --base-url <hosted-url> --force` first."
        )
    data = json.loads(outbox_path.read_text())
    api_key = os.environ.get("RESEND_API_KEY")
    if not api_key:
        raise ValueError("RESEND_API_KEY must be set in reelforge/.env")
    sender = data.get("from") or os.environ.get("EMAIL_FROM")
    if not sender:
        raise ValueError("No 'from' in outbox and EMAIL_FROM not set")
    payload = {
        "from": sender,
        "to": to_override or data.get("to"),
        "subject": data.get("subject") or "Your AI Visibility Audit",
        "html": data.get("html") or "",
        "text": data.get("text") or "",
    }
    if not payload["to"]:
        raise ValueError(f"No recipient for slug {slug}")
    req = urllib.request.Request(
        RESEND_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            # Resend sits behind Cloudflare, which 403s the default Python-urllib UA (error 1010).
            "User-Agent": "ReelForge-Outreach/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return str(body.get("id", ""))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Resend HTTP {e.code}: {detail[:300]}") from None


# --------------------------------------------------------------------------- #
# SMTP Email Sender (legacy; superseded by Resend above — kept for --smtp-test)
# --------------------------------------------------------------------------- #
def send_email_with_attachments(
    to_email: str, 
    subject: str, 
    body: str, 
    pdf_path: Path, 
    mp4_path: Path
):
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "")
    password = os.environ.get("SMTP_PASSWORD", "")
    sender = os.environ.get("SMTP_FROM", user)

    if not user or not password:
        raise ValueError("SMTP_USER and SMTP_PASSWORD must be set in .env")

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = subject

    msg.attach(MIMEText(body, "plain"))

    # Attach PDF
    if pdf_path.exists():
        with open(pdf_path, "rb") as f:
            part = MIMEApplication(f.read(), _subtype="pdf")
            part.add_header("Content-Disposition", "attachment", filename=pdf_path.name)
            msg.attach(part)
    else:
        print(f"  Warning: PDF attachment does not exist: {pdf_path}")

    # Attach MP4
    if mp4_path.exists():
        with open(mp4_path, "rb") as f:
            part = MIMEApplication(f.read(), _subtype="mp4")
            part.add_header("Content-Disposition", "attachment", filename=mp4_path.name)
            msg.attach(part)
    else:
        print(f"  Warning: Video attachment does not exist: {mp4_path}")

    with smtplib.SMTP(host, port) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)


# --------------------------------------------------------------------------- #
# WhatsApp Web Automator
# --------------------------------------------------------------------------- #
def whatsapp_login():
    """Launch browser to let the user scan the WhatsApp Web QR code."""
    from playwright.sync_api import sync_playwright
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    print("Launching Chromium. Please scan the QR code in the browser window to log in...")
    with sync_playwright() as p:
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(SESSION_DIR),
            headless=False,
            viewport={"width": 1024, "height": 768}
        )
        page = browser.new_page()
        page.goto("https://web.whatsapp.com")
        print("Waiting for you to log in. Close the browser window once fully logged in and synced.")
        # Keep window open until user closes it
        while not page.is_closed():
            try:
                page.wait_for_timeout(1000)
            except Exception:
                break
        browser.close()
    print("Session state saved successfully.")


def send_whatsapp_outreach(phone: str, text: str, pdf_path: Path, mp4_path: Path):
    """Automate Web WhatsApp to send customized messages and attachments."""
    from playwright.sync_api import sync_playwright
    import urllib.parse
    
    if not SESSION_DIR.exists():
        raise RuntimeError("WhatsApp session cache not found. Run --whatsapp-login first.")
    
    clean_phone = re.sub(r"[^\d+]", "", phone)
    if not clean_phone.startswith("+"):
        clean_phone = f"+{clean_phone}" # Ensure country code prefix

    encoded_text = urllib.parse.quote(text)
    wa_url = f"https://web.whatsapp.com/send?phone={clean_phone}&text={encoded_text}"

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(SESSION_DIR),
            headless=False, # Must be headful to allow WhatsApp Web to run correctly
            viewport={"width": 1280, "height": 800}
        )
        page = context.new_page()
        print(f"  Navigating to chat for {clean_phone}...")
        page.goto(wa_url)
        
        # Wait for chat input or loaded elements or invalid popup (checked iteratively)
        chat_loaded = False
        invalid_detected = False
        invalid_text = ""
        
        for i in range(45):
            if page.locator("div[contenteditable='true']").first.is_visible():
                chat_loaded = True
                break
                
            # Check for invalid number modals/popups
            for popup_sel in ["text=\"isn't on WhatsApp\"", "text=\"Phone number shared via url is invalid\"", "text=\"OK\""]:
                try:
                    loc = page.locator(popup_sel).first
                    if loc.is_visible():
                        invalid_detected = True
                        invalid_text = loc.text_content() or "invalid popup"
                        break
                except Exception:
                    pass
            if invalid_detected:
                break
                
            page.wait_for_timeout(1000)
            
        if invalid_detected:
            raise ValueError(f"WhatsApp report: Phone number is invalid or not on WhatsApp ({invalid_text}).")
        if not chat_loaded:
            raise RuntimeError("WhatsApp report: Chat window failed to load in time (timeout 45s).")

        # Let text auto-fill and submit
        page.keyboard.press("Enter")
        page.wait_for_timeout(2000)        # File attachments attachment button click
        attach_btn = None
        # Try common selectors for the WhatsApp Web Attach/Plus menu:
        for selector in ["span[data-icon='plus']", "div[title='Attach']", "button[aria-label='Attach']", "div[aria-label='Attach']"]:
            loc = page.locator(selector)
            try:
                loc.wait_for(state="visible", timeout=3000)
                attach_btn = loc
                break
            except Exception:
                continue

        if attach_btn:
            # Click it to open the attach popup menu
            attach_btn.click()
            page.wait_for_timeout(1500)
            
            # Attaching Document (PDF)
            if pdf_path.exists():
                print(f"  Attaching report PDF: {pdf_path.name}...")
                doc_btn = None
                for selector in ["span:has-text('Document')", "button[aria-label='Document']", "span[data-icon='attach-document']"]:
                    loc = page.locator(selector)
                    try:
                        loc.wait_for(state="visible", timeout=2000)
                        doc_btn = loc
                        break
                    except Exception:
                        continue
                
                if doc_btn:
                    with page.expect_file_chooser() as fc_info:
                        doc_btn.click()
                    file_chooser = fc_info.value
                    file_chooser.set_files(str(pdf_path))
                    page.wait_for_timeout(3000)
                    
                    # Click send button in preview screen
                    send_btn = None
                    for selector in ["div[aria-label='Send']", "span[data-icon='send']", "button:has(span[data-icon='send'])", "button[aria-label='Send']"]:
                        loc = page.locator(selector)
                        try:
                            loc.wait_for(state="visible", timeout=10000)
                            send_btn = loc
                            print(f"  Found PDF send button: {selector}")
                            break
                        except Exception:
                            continue
                    if send_btn:
                        send_btn.click()
                    else:
                        print("  PDF send button not found, falling back to Enter...")
                        page.keyboard.press("Enter")
                    page.wait_for_timeout(3000)
                else:
                    print("  Warning: Document attach button not found.")

            # Attaching Photos & Videos (MP4)
            if mp4_path.exists():
                print(f"  Attaching Video: {mp4_path.name}...")
                attach_btn.click()
                page.wait_for_timeout(1500)
                
                media_btn = None
                for selector in ["span:has-text('Photos & videos')", "span:has-text('Photos & Videos')", "button[aria-label='Photos & Videos']", "span[data-icon='attach-image']"]:
                    loc = page.locator(selector)
                    try:
                        loc.wait_for(state="visible", timeout=2000)
                        media_btn = loc
                        break
                    except Exception:
                        continue
                
                if media_btn:
                    with page.expect_file_chooser() as fc_info:
                        media_btn.click()
                    file_chooser = fc_info.value
                    file_chooser.set_files(str(mp4_path))
                    page.wait_for_timeout(4000)
                    
                    send_btn = None
                    for selector in ["div[aria-label='Send']", "span[data-icon='send']", "button:has(span[data-icon='send'])", "button[aria-label='Send']"]:
                        loc = page.locator(selector)
                        try:
                            loc.wait_for(state="visible", timeout=10000)
                            send_btn = loc
                            print(f"  Found Video send button: {selector}")
                            break
                        except Exception:
                            continue
                    if send_btn:
                        send_btn.click()
                    else:
                        print("  Video send button not found, falling back to Enter...")
                        page.keyboard.press("Enter")
                    page.wait_for_timeout(4000)
                else:
                    print("  Warning: Photos & videos attach button not found.")
        else:
            print("  Warning: WhatsApp attachment menu not found. Text sent, but media skipped.")

        context.close()


# --------------------------------------------------------------------------- #
# CLI Runner
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--whatsapp", action="store_true", help="Send WhatsApp messages")
    ap.add_argument("--email", action="store_true", help="Send emails")
    ap.add_argument("--slug", help="Process a single client only")
    ap.add_argument("--limit", type=int, default=0, help="Only process first N clients")
    ap.add_argument("--dry-run", action="store_true", help="Print actions instead of executing")
    ap.add_argument("--whatsapp-login", action="store_true", help="Launch browser to scan WhatsApp QR code")
    ap.add_argument("--smtp-test", action="store_true", help="Validate SMTP configurations and credentials")
    ap.add_argument("--seed", help="Send ALL emails to THIS address instead (QA to yourself)")
    args = ap.parse_args()

    if args.whatsapp_login:
        whatsapp_login()
        return

    if args.smtp_test:
        print("Validating SMTP connections...")
        host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
        port = int(os.environ.get("SMTP_PORT", "587"))
        user = os.environ.get("SMTP_USER", "")
        password = os.environ.get("SMTP_PASSWORD", "")
        if not user or not password:
            sys.exit("Error: SMTP_USER or SMTP_PASSWORD is not set in .env")
        try:
            with smtplib.SMTP(host, port, timeout=10) as server:
                server.starttls()
                server.login(user, password)
            print("✓ SMTP login check passed successfully!")
        except Exception as e:
            sys.exit(f"✗ SMTP login check failed: {e}")
        return

    if not args.whatsapp and not args.email and not args.dry_run:
        sys.exit("Error: Specify at least one action --whatsapp, --email, or --dry-run.")

    # Load clients database
    if not CLIENTS_JSON.exists():
        sys.exit(f"Error: clients.json not found at {CLIENTS_JSON}")
    
    blob = json.loads(CLIENTS_JSON.read_text())
    clients = blob.get("clients", [])
    
    if args.slug:
        clients = [c for c in clients if c["slug"] == args.slug]
        if not clients:
            sys.exit(f"Error: Client slug '{args.slug}' not found.")

    if args.limit and args.limit > 0:
        clients = clients[:args.limit]

    print(f"Beginning outreach campaign run for {len(clients)} client(s)...")

    n_ok = n_failed = 0
    history = load_history()
    

    for i, c in enumerate(clients, 1):
        slug = c["slug"]
        tag = f"[{i}/{len(clients)}] {slug}"
        print(f"\n{tag} processing...")

        try:
            # Check history to see if already sent
            client_hist = history.get(slug, {"email": False, "whatsapp": False})
            email_already_sent = client_hist.get("email", False)
            whatsapp_already_sent = client_hist.get("whatsapp", False)

            email_to_send = False
            if args.email:
                if not c.get("email"):
                    print("  Email: Skipped (no email address listed)")
                elif email_already_sent:
                    print("  Email: Skipped (already sent previously)")
                else:
                    email_to_send = True

            whatsapp_to_send = False
            if args.whatsapp:
                if not c.get("phone"):
                    print("  WhatsApp: Skipped (no phone number listed)")
                elif whatsapp_already_sent:
                    print("  WhatsApp: Skipped (already sent previously)")
                else:
                    whatsapp_to_send = True

            # If no actions are requested or both are skipped/not applicable, skip client
            if not email_to_send and not whatsapp_to_send:
                print("  Skipped: No pending email/whatsapp actions for this client.")
                continue

            pdf_path = OUT_DIR / f"{slug}.pdf"
            mp4_path = ROOT / "data" / "audit_campaign" / "videos" / f"{slug}.mp4"
            outbox_path = OUTBOX_DIR / f"{slug}.json"

            # Readiness is per-channel now: email uses the rendered outbox (finalized
            # HTML + hosted links, no attachments); WhatsApp still needs the PDF + MP4.
            if email_to_send and not outbox_path.exists():
                print("  Email: Skipped (outbox not rendered — run render_emails.js --base-url <url>)")
                email_to_send = False
            if whatsapp_to_send and (not pdf_path.exists() or not mp4_path.exists()):
                missing = []
                if not pdf_path.exists():
                    missing.append("PDF")
                if not mp4_path.exists():
                    missing.append("Video")
                print(f"  WhatsApp: Skipped (not ready yet, missing: {', '.join(missing)})")
                whatsapp_to_send = False
            if not email_to_send and not whatsapp_to_send:
                print("  Skipped: nothing ready to send for this client.")
                continue

            # WhatsApp still needs the parsed text copy; email uses the outbox HTML.
            msg_data = parse_messages_file(slug) if whatsapp_to_send else None

            # 1. Email via Resend (finalized HTML template + hosted links)
            email_success = False
            if email_to_send:
                recipient = args.seed or c["email"]
                if args.dry_run:
                    print(f"  [Dry-Run] Email to {recipient} via Resend (finalized HTML)")
                    email_success = True
                else:
                    print(f"  Sending email to {recipient} via Resend...")
                    try:
                        rid = send_email_via_resend(slug, to_override=args.seed)
                        print(f"  ✓ Email sent (resend_id={rid}).")
                        email_success = True
                        # QA/seed sends must NOT mark the real prospect as done.
                        if not args.seed:
                            history.setdefault(slug, {})["email"] = True
                            save_history(history)
                    except Exception as e:
                        print(f"  ✗ Email failed: {e}")

            # 2. Handle WhatsApp delivery
            whatsapp_success = False
            if whatsapp_to_send:
                phone = c.get("phone")
                if args.dry_run:
                    print(f"  [Dry-Run] WhatsApp to {phone}")
                    print(f"    Message: {msg_data['whatsapp_body'][:150]}...")
                    whatsapp_success = True
                else:
                    print(f"  Sending WhatsApp message to {phone}...")
                    try:
                        send_whatsapp_outreach(
                            phone=phone,
                            text=msg_data["whatsapp_body"],
                            pdf_path=pdf_path,
                            mp4_path=mp4_path
                        )
                        print("  ✓ WhatsApp message sent.")
                        whatsapp_success = True
                        history.setdefault(slug, {})["whatsapp"] = True
                        save_history(history)
                        time.sleep(5) # Cooldown between automated messages
                    except ValueError as ve:
                        print(f"  ✗ WhatsApp failed (invalid number): {ve}")
                        history.setdefault(slug, {})["whatsapp"] = "invalid"
                        save_history(history)
                        whatsapp_success = True

            if (email_to_send and email_success) or (whatsapp_to_send and whatsapp_success):
                n_ok += 1
        except Exception as e:
            n_failed += 1
            print(f"  ✗ Failed: {e}")

    print(f"\nOutreach run complete: {n_ok} succeeded, {n_failed} failed.")


if __name__ == "__main__":
    main()
