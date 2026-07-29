import json
from pathlib import Path

CLIENTS_JSON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/clients.json")
blob = json.loads(CLIENTS_JSON.read_text())
clients = blob["clients"]

for c in clients:
    if c["slug"] == "apex-physiotherapy-sports-rehab":
        c["phone"] = "+919353692517"
        print(f"Updated {c['slug']} phone to {c['phone']}")

CLIENTS_JSON.write_text(json.dumps(blob, indent=2))
print("clients.json updated successfully.")
