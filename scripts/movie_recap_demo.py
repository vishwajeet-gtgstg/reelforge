"""Demo: produce a real movie-recap reel from the 60s Hindi video.

Pipeline: ASR transcribe → heuristic emotional analysis → cut moments → ElevenLabs VO → captions → render.
"""
import os, sys, shutil, subprocess, tempfile

os.environ.setdefault("REELFORGE_PROFILE", "local")
for line in open(".env"):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k, v)

from reelforge.core.ids import new_id
from reelforge.control.orchestrator import Orchestrator
from reelforge.tenant.bootstrap import bootstrap_self_account
from reelforge.tenant.store import get_tenant_store
from reelforge.data.store import get_asset_store
from reelforge.providers.base import Capability

MOVIE = os.environ.get("RECAP_MOVIE", "data/source_videos/k3g_scene.mp4")
MOOD = os.environ.get("RECAP_MOOD", "sad")

print(f"=== Movie Recap Demo: {MOVIE} (mood: {MOOD}) ===")

# Step 1: Transcribe
print("\n1. Transcribing movie (faster-whisper)...")
from reelforge.agents.base import StepContext
bootstrap_self_account(get_tenant_store())
orch = Orchestrator()
settings = orch.settings
ctx = StepContext(
    registry=__import__("reelforge.providers.registry", fromlist=["get_registry"]).get_registry(settings),
    assets=get_asset_store(), settings=settings, tenant_id="self", job_id="demo",
    tenant_store=orch.tenant_store,
)

from reelforge.core.types import AssetRef
movie_ref = ctx.assets.put(MOVIE, tenant_id="self", kind="video", mime="video/mp4", original_name="movie.mp4")

asr = ctx.registry.get(Capability.ASR)
transcript = asr.transcribe(movie_ref, lang_hint="hi")
print(f"   transcribed: {len(transcript.segments)} segments, langs={transcript.detected_langs}")
for i, seg in enumerate(transcript.segments[:5]):
    print(f"   [{seg.start_ms//1000}s] {seg.text[:80]}")

# Step 2: Analyze (heuristic — picks evenly spaced emotional moments)
print("\n2. Analyzing emotional moments...")
from reelforge.generate.movie_analyzer import MovieAnalyzer
analyzer = MovieAnalyzer()
analysis = analyzer.analyze(ctx, transcript, mood=MOOD, target_duration_s=20.0)
print(f"   hook: {analysis.get('hook','')[:80]}")
for i, m in enumerate(analysis.get("moments", [])):
    print(f"   moment {i}: [{m['start_s']:.0f}s-{m['end_s']:.0f}s] {m.get('narration','')[:60]}")

# Step 3: Cut moments + voiceover + render
print("\n3. Cutting moments + voiceover + captions...")
from reelforge.generate.movie_recap_assembler import MovieRecapAssembler
from reelforge.generate.mood_loader import load_mood
mood_config = load_mood(MOOD)

assembler = MovieRecapAssembler()
movie_local = str(ctx.assets.get_local(movie_ref.asset_id, "self"))
reel_ref, manifest = assembler.assemble(ctx, movie_local, analysis, mood_config)

# Copy to viewable location
reel_path = str(ctx.assets.get_local(reel_ref.asset_id, "self"))
shutil.copy2(reel_path, "your_movie_recap.mp4")

# Probe
out = subprocess.check_output(
    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height",
     "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1", "your_movie_recap.mp4"],
    text=True)
size = os.path.getsize("your_movie_recap.mp4")
print(f"\n=== RESULT ===")
print(f"reel: your_movie_recap.mp4")
print(f"probe: {out.strip()}")
print(f"size: {round(size/1e6, 2)} MB")
print(f"hook: {analysis.get('hook','')[:80]}")
print(f"cta: {analysis.get('cta','')[:80]}")
