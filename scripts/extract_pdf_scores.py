import json
import re
from pathlib import Path
import sys

# Ensure pypdf is installed/loaded
try:
    import pypdf
except ImportError:
    print("pypdf not found. Please run with: uv run --with pypdf python ...")
    sys.exit(1)

OUT_DIR = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/out")
CLIENTS_JSON = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/clients.json")
DATA_DIR = Path("/Users/gtgstg/kre8on-platform/marketing/audit-template/data")

def extract_score_from_pdf(pdf_path: Path) -> int:
    reader = pypdf.PdfReader(pdf_path)
    text = ""
    for page in reader.pages:
        text += page.extract_text() or ""
        
    # Search for "X out of 100" or similar
    match = re.search(r"(\d+)\s*(?:out of 100|Score)", text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    
    # Try searching for single standalone numbers at start of text lines
    # often PDF text extract has "17" on its own line near the score ring
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    for line in lines[:15]:
        if line.isdigit() and 0 <= int(line) <= 100:
            return int(line)
            
    return None

# Load clients
clients_blob = json.loads(CLIENTS_JSON.read_text())
clients = clients_blob["clients"]

print("Beginning score extraction from PDF files...")
pdf_scores = {}
for c in clients:
    slug = c["slug"]
    pdf_path = OUT_DIR / f"{slug}.pdf"
    if pdf_path.exists():
        score = extract_score_from_pdf(pdf_path)
        if score is not None:
            pdf_scores[slug] = score
        else:
            print(f"  Warning: Could not extract score for {slug}")
    else:
        print(f"  Warning: PDF not found for {slug}")

print(f"Extracted {len(pdf_scores)} scores from PDF files.")

# Update clients.json
updated_clients_count = 0
for c in clients:
    slug = c["slug"]
    if slug in pdf_scores:
        c["score"] = pdf_scores[slug]
        updated_clients_count += 1

CLIENTS_JSON.write_text(json.dumps(clients_blob, indent=2))
print(f"Updated {updated_clients_count} scores in clients.json.")

# Update data/*.json
updated_data_count = 0
for slug, score in pdf_scores.items():
    data_path = DATA_DIR / f"{slug}.json"
    if data_path.exists():
        data_blob = json.loads(data_path.read_text())
        data_blob["score"] = score
        # Also sync enginesMentioning / mentioned flags to match the score!
        # If score is > 0, make sure engines show mention!
        if score > 0:
            data_blob["enginesMentioning"] = 1
            for eng in data_blob.get("engines", []):
                if eng["name"] == "ChatGPT":
                    eng["mentioned"] = True
        else:
            data_blob["enginesMentioning"] = 0
            for eng in data_blob.get("engines", []):
                if eng["name"] == "ChatGPT":
                    eng["mentioned"] = False
                    
        data_path.write_text(json.dumps(data_blob, indent=2))
        updated_data_count += 1

print(f"Updated {updated_data_count} data JSON files with the PDF scores.")
