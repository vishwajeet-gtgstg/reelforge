import sys
import time
import subprocess
from pathlib import Path
import json

# Parse options
whatsapp = "--whatsapp" in sys.argv
email = "--email" in sys.argv

print(f"Starting automation: whatsapp={whatsapp}, email={email}")

CLIENTS_JSON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/clients.json")
with open(CLIENTS_JSON) as f:
    clients = json.load(f)["clients"]
slugs = [c["slug"] for c in clients]

HISTORY_FILE = Path("/Users/gtgstg/reelforge/data/outreach_history.json")

def get_remaining():
    try:
        with open(HISTORY_FILE) as f:
            hist = json.load(f)
    except Exception:
        hist = {}
    
    remaining = []
    for s in slugs:
        h = hist.get(s, {})
        w_ok = h.get("whatsapp", False) if whatsapp else True
        e_ok = h.get("email", False) if email else True
        if not w_ok or not e_ok:
            remaining.append(s)
    return remaining

# Outer loop runs until remaining is empty or rendering stops
while True:
    rem = get_remaining()
    if not rem:
        print("All clients processed successfully!")
        break
        
    print(f"\n==================================================")
    print(f"{len(rem)} clients remaining. Triggering send_campaign.py...")
    print(f"==================================================")
    
    cmd = ["uv", "run", "python", "scripts/send_campaign.py"]
    if whatsapp:
        cmd.append("--whatsapp")
    if email:
        cmd.append("--email")
        
    # Run the campaign sender
    subprocess.run(cmd)
    
    # Check if rendering task is still active
    ps = subprocess.run(["ps", "aux"], capture_output=True, text=True)
    rendering_active = "audit_batch_videos.py" in ps.stdout or "rebuild_campaign.sh" in ps.stdout
    
    if not rendering_active:
        print("\nVideo rendering is no longer active. Running final sweep...")
        # Run one last sweep to catch the final batch of videos
        subprocess.run(cmd)
        remaining_now = get_remaining()
        print(f"Final sweep complete. {len(remaining_now)} clients left unsent.")
        break
        
    print("\nSleeping 45 seconds before checking for newly rendered videos...")
    time.sleep(45)
