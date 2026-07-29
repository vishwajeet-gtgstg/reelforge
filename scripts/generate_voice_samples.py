#!/usr/bin/env python3
import os
import httpx
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

key = os.environ.get("ELEVENLABS_API_KEY")
if not key:
    print("Error: ELEVENLABS_API_KEY is not set in .env")
    exit(1)

VOICES = {
    "Amit_Male_Commercial": "GmxTc9oJaW27NFnQFhtv",
    "Sonal_Female_Premium": "NyZqLdjqUb8SpOUKIlWT",
    "Rahul_Male_Natural": "9E99JxOBgPthFVtuHXqD",
    "Anjali_Female_Teacher": "Kfn3fYy8XcPyUvbTxn1H",
}

OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "audit_campaign" / "voice_samples"
OUT_DIR.mkdir(parents=True, exist_ok=True)

sample_text = "Hello! This is a test of the Elevenlabs Indian English voiceover for your A I Visibility Audit."

headers = {
    "xi-api-key": key,
    "content-type": "application/json",
    "accept": "audio/mpeg"
}

url_template = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/stream?output_format=mp3_44100_128"

for name, voice_id in VOICES.items():
    print(f"Generating sample for {name} ({voice_id})...")
    payload = {
        "text": sample_text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75
        }
    }
    r = httpx.post(url_template.format(voice=voice_id), headers=headers, json=payload, timeout=60.0)
    if r.status_code == 200:
        out_file = OUT_DIR / f"{name}.mp3"
        out_file.write_bytes(r.content)
        print(f"Saved: {out_file}")
    else:
        print(f"Failed for {name}: {r.status_code} - {r.text}")

print("All samples generated successfully in:", OUT_DIR)
