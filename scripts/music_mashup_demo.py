"""Demo: real Devdas scene + real Ae Dil Hai Mushkil song → emotional reel.

The VIRAL format: movie scene clips + trending song layered over. Song IS the audio.
Optional: short Hinglish intro VO + song plays underneath.
"""
import os, shutil, subprocess, tempfile

os.environ.setdefault("REELFORGE_PROFILE", "local")
for line in open(".env"):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k, v)

from reelforge.core.config import load_config
from reelforge.data.store import get_asset_store
from reelforge.providers.registry import get_registry, reset_registry
from reelforge.tenant.store import get_tenant_store, reset_tenant_store
from reelforge.tenant.bootstrap import bootstrap_self_account
from reelforge.agents.base import StepContext

reset_registry(); reset_tenant_store()
settings = load_config()
store = get_asset_store()
reg = get_registry(settings)
bootstrap_self_account(get_tenant_store())

ctx = StepContext(registry=reg, assets=store, settings=settings, tenant_id="self",
                  tenant_store=get_tenant_store(), job_id="music-mashup")

MOVIE = "data/source_videos/k3g_scene.mp4"  # Devdas emotional scene (260s)
SONG = [f for f in os.listdir("data/music") if f.endswith(".mp3")][0]
SONG_PATH = f"data/music/{SONG}"
print(f"Movie: {MOVIE}")
print(f"Song: {SONG_PATH}")

# Step 1: Transcribe the movie (find dialogue moments)
print("\n1. Transcribing movie...")
from reelforge.providers.base import Capability
movie_ref = store.put(MOVIE, tenant_id="self", kind="video", mime="video/mp4", original_name="devdas.mp4")
asr = reg.get(Capability.ASR)
transcript = asr.transcribe(movie_ref)
print(f"   {len(transcript.segments)} segments, lang={transcript.detected_langs}")

# Step 2: Analyze beats from the song
print("\n2. Analyzing song beats...")
from reelforge.render.beat_sync import analyze_beats
beat_info = analyze_beats(SONG_PATH)
print(f"   tempo={beat_info.tempo:.0f} BPM, {len(beat_info.beat_times)} beats")

# Step 3: Find the most emotional moments (heuristic: pick moments with dialogue)
print("\n3. Finding emotional moments...")
segs = transcript.segments
# Pick the 4 segments with the most words (usually the most intense dialogue)
scored = sorted(segs, key=lambda s: len(s.words), reverse=True)
top_moments = sorted(scored[:4], key=lambda s: s.start_ms)
print(f"   picked {len(top_moments)} emotional moments:")
for m in top_moments:
    print(f"   [{m.start_ms//1000}s] {m.text[:60]}")

# Step 4: Cut moments from the movie + layer song
print("\n4. Cutting + layering song...")
movie_local = str(store.get_local(movie_ref.asset_id, "self"))
tmpdir = tempfile.mkdtemp(prefix="rf_music_")

# Cut 4 clips of ~4s each from the movie
clips = []
for i, m in enumerate(top_moments):
    start = m.start_ms / 1000
    end = min(start + 4, (m.end_ms or m.start_ms + 4000) / 1000)
    clip = os.path.join(tmpdir, f"clip_{i}.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{start:.1f}", "-to", f"{end:.1f}", "-i", movie_local,
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24", "-an", clip
    ], check=True, timeout=30)
    clips.append(clip)

# Concatenate clips
concat_list = os.path.join(tmpdir, "list.txt")
with open(concat_list, "w") as f:
    for c in clips:
        f.write(f"file '{c}'\n")
concat_out = os.path.join(tmpdir, "concat.mp4")
subprocess.run([
    "ffmpeg", "-y", "-loglevel", "error",
    "-f", "concat", "-safe", "0", "-i", concat_list, "-c", "copy", concat_out
], check=True, timeout=30)

# Layer the SONG over the concatenated video (song is the main audio)
final = os.path.join(tmpdir, "final.mp4")
total_dur = sum(min(4, (m.end_ms or m.start_ms + 4000) / 1000 - m.start_ms / 1000) for m in top_moments)
subprocess.run([
    "ffmpeg", "-y", "-loglevel", "error",
    "-i", concat_out, "-i", SONG_PATH,
    "-filter_complex",
    # Song: trim to reel duration, loop if needed, loudnorm to -14 LUFS
    f"[1:a]atrim=0:{total_dur:.1f},asetpts=PTS-STARTPTS,"
    f"aloop=loop=-1:size=2e9,loudnorm=I=-14:TP=-1:LRA=11[a]",
    "-map", "0:v", "-map", "[a]",
    "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "128k",
    "-t", f"{total_dur:.1f}", final
], check=True, timeout=60)

# Step 5: Add captions (lyrics-style)
print("\n5. Adding captions...")
from reelforge.core.types import Caption, ReelManifest
from reelforge.render.ffmpeg_render import render_reel
from reelforge.render import measure_lufs

dur_ms = int(total_dur * 1000)
captions = []
lyrics = [
    "Ae dil hai mushkil...",
    "Milega dusra aashiq",
    "Par teri tarah nahi hoga",
    "Follow for more ❤️",
]
offset = 0
for lyric in lyrics:
    words = lyric.split()
    captions.append(Caption(
        start_ms=offset, end_ms=offset + 3000, words=words,
        word_times=[[offset + j * 800, offset + (j+1) * 800] for j in range(len(words))],
        style="lyrics", face_safe=True))
    offset += 3000

manifest = ReelManifest(
    source_job_id="music-mashup", sha256="pending", duration_ms=dur_ms, fps=24,
    width=1080, height=1920, lufs=-14.0, captions=captions,
    hook={"text": "Ae Dil Hai Mushkil ❤️", "ms_range": [0, 2000]},
    cta={"text": "Follow for more ❤️", "ms_range": [max(0, dur_ms-2500), dur_ms]},
    reframes=[{"ms_range": [0, dur_ms], "crop_x": 0.5, "crop_y": 0.45}],
    language="hi",
    visual_effects={"progress_bar": True},
)

tmp_render = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
tmp_render.close()
render_reel(source=final, clip_start_ms=0, clip_end_ms=dur_ms,
            manifest=manifest.model_dump(mode="json"),
            reframe={"crop_x": 0.5, "crop_y": 0.45}, out_path=tmp_render.name)

# Store + copy
reel_ref = store.put(tmp_render.name, tenant_id="self", kind="reel", mime="video/mp4",
                     original_name="music_mashup.mp4", move=True)
reel_path = str(store.get_local(reel_ref.asset_id, "self"))
shutil.copy2(reel_path, "your_song_mashup.mp4")

out = subprocess.check_output(
    ["ffprobe","-v","error","-show_entries","stream=codec_type,codec_name,width,height",
     "-show_entries","format=duration","-of","default=noprint_wrappers=1","your_song_mashup.mp4"],
    text=True)
print(f"\n=== RESULT ===")
print(f"Reel: your_song_mashup.mp4")
print(f"Probe: {out.strip()}")
print(f"Size: {round(os.path.getsize('your_song_mashup.mp4')/1e6,2)} MB")
print(f"Song: {SONG}")
print(f"Duration: {total_dur:.1f}s (4 emotional Devdas scenes + Ae Dil Hai Mushkil)")
