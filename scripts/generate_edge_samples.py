#!/usr/bin/env python3
import asyncio
from pathlib import Path
import subprocess

OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "audit_campaign" / "edge_samples"
OUT_DIR.mkdir(parents=True, exist_ok=True)

sample_text = (
    "You're losing customers you'll never even see. Watch this. "
    "This is how your next customer searches now. Not Google. "
    "ChatGPT. Gemini. And Google's new A-I mode."
)

CONFIGS = [
    ("NeerjaExpressive_rate0", "en-IN-NeerjaExpressiveNeural", "+0%"),
    ("NeerjaExpressive_rate10", "en-IN-NeerjaExpressiveNeural", "+10%"),
    ("NeerjaExpressive_rate16", "en-IN-NeerjaExpressiveNeural", "+16%"),
    ("Neerja_rate0", "en-IN-NeerjaNeural", "+0%"),
    ("Neerja_rate10", "en-IN-NeerjaNeural", "+10%"),
    ("Prabhat_rate0", "en-IN-PrabhatNeural", "+0%"),
    ("Prabhat_rate10", "en-IN-PrabhatNeural", "+10%"),
]

async def generate_one(name, voice, rate):
    import edge_tts
    mp3 = OUT_DIR / f"{name}.mp3"
    print(f"Generating: {name} (voice={voice}, rate={rate})...")
    await edge_tts.Communicate(sample_text, voice, rate=rate).save(str(mp3))
    print(f"Saved: {mp3}")

async def main():
    tasks = [generate_one(n, v, r) for n, v, r in CONFIGS]
    await asyncio.gather(*tasks)
    print("\nAll edge-tts samples generated successfully in:", OUT_DIR)

if __name__ == "__main__":
    asyncio.run(main())
