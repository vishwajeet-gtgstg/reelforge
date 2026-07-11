"""Beat analysis + beat-synced cutting for mood mashup composition.

librosa detects beats/tempo from the music track → ffmpeg cuts the movie scene at beat
boundaries so cuts land ON the beat (the #1 technique for viral music-video reels).
"""

from __future__ import annotations

import subprocess
import tempfile
import os

from reelforge.core.logging import get_logger
from reelforge.core.types import BeatInfo

log = get_logger("reelforge.render.beat_sync")


def analyze_beats(audio_path: str) -> BeatInfo:
    """Detect tempo + beat timestamps from an audio file via librosa."""
    import librosa
    import numpy as np

    y, sr = librosa.load(audio_path, sr=22050, mono=True)
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    # Handle librosa versions where tempo is a numpy array
    import numpy as np
    if isinstance(tempo, np.ndarray):
        tempo = float(tempo.item()) if tempo.size == 1 else float(tempo[0])
    beat_times = librosa.frames_to_time(beat_frames, sr=sr)
    if isinstance(beat_times, np.ndarray):
        beat_times = beat_times.tolist()

    # Energy curve (RMS in 0.5s windows)
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=512)[0]
    # Downsample to ~0.5s windows
    window = int(sr / 512 * 0.5)
    energy_curve = [float(np.mean(rms[i:i + window])) for i in range(0, len(rms), window)]

    log.info("beat.analyze", tempo=round(float(tempo), 1), beats=len(beat_times),
             duration_s=round(len(y) / sr, 1))
    return BeatInfo(tempo=float(tempo), beat_times=beat_times, energy_curve=energy_curve)


def analyze_beats_from_url(url: str) -> BeatInfo:
    """Download a preview URL → temp wav → analyze beats."""
    import httpx
    tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    tmp.close()
    try:
        r = httpx.get(url, timeout=30, follow_redirects=True)
        if r.status_code >= 400:
            log.warning("beat.download_failed", url=url[:60], status=r.status_code)
            return BeatInfo(tempo=90, beat_times=[0.66 * i for i in range(20)])
        with open(tmp.name, "wb") as f:
            f.write(r.content)
        return analyze_beats(tmp.name)
    except Exception as e:  # noqa: BLE001
        log.warning("beat.analyze_failed", error=str(e))
        return BeatInfo(tempo=90, beat_times=[0.66 * i for i in range(20)])
    finally:
        os.unlink(tmp.name)


def cut_at_beats(video_path: str, beat_times: list[float], max_segments: int = 8) -> list[str]:
    """Cut a video into segments at beat timestamps. Returns list of clip paths."""
    tmpdir = tempfile.mkdtemp(prefix="rf_beatcut_")
    clips = []

    # Ensure we have cut points
    cuts = beat_times[:max_segments + 1] if len(beat_times) > max_segments else beat_times
    if len(cuts) < 2:
        return [video_path]

    for i in range(len(cuts) - 1):
        start, end = cuts[i], cuts[i + 1]
        if end - start < 0.3:
            continue
        clip_path = os.path.join(tmpdir, f"clip_{i}.mp4")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
                 "-i", video_path, "-c", "copy", clip_path],
                check=True, timeout=30)
            clips.append(clip_path)
        except Exception:  # noqa: BLE001
            continue

    log.info("beat.cut", segments=len(clips), beats=len(cuts))
    return clips if clips else [video_path]
