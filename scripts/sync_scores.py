import json
from pathlib import Path

CLIENTS_JSON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/clients.json")
DATA_DIR = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/data")

blob = json.loads(CLIENTS_JSON.read_text())
clients = blob["clients"]

updated_count = 0
for c in clients:
    slug = c["slug"]
    data_path = DATA_DIR / f"{slug}.json"
    if data_path.exists():
        data_blob = json.loads(data_path.read_text())
        old_score = c.get("score")
        new_score = data_blob.get("score", 0)
        c["score"] = new_score
        updated_count += 1
        print(f"  {slug}: {old_score} -> {new_score}")
    else:
        print(f"  Warning: Data file not found for {slug}")

CLIENTS_JSON.write_text(json.dumps(blob, indent=2))
print(f"Sync complete. Updated {updated_count} client scores in clients.json.")
