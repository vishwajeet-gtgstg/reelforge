"""QualityGuard: automated visual quality check on the rendered reel (G-quality).

Extracts frames from the reel and checks them via opencv heuristics — catches issues
AUTOMATICALLY so the user doesn't have to spot them:
  - Caption overlap (multiple text layers stacked in the caption zone)
  - Blur / low sharpness (Laplacian variance)
  - Color cartoonishness (over-saturated = AI-artifact, not photorealistic)
  - Dark/empty frames (render failure)

Returns a QualityReport{score, issues[]}. The orchestrator logs issues and can trigger
a re-render if critical.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from reelforge.agents.base import Agent, StepContext
from reelforge.core.logging import get_logger

log = get_logger("reelforge.quality_guard")

_SHARPNESS_MIN = 50.0      # Laplacian variance below this = blurry
_SATURATION_MAX = 0.45     # Mean saturation above this = cartoonish/over-processed


class QualityIssue(BaseModel if (BaseModel := __import__("pydantic").BaseModel) else object):
    severity: str = "warning"    # warning | critical
    category: str = ""           # caption_overlap | blur | saturation | dark
    detail: str = ""
    frame_s: float = 0.0


class QualityReport(BaseModel if (BaseModel := __import__("pydantic").BaseModel) else object):
    score: float = 1.0          # 0 (bad) to 1 (excellent)
    issues: list = []
    frames_checked: int = 0


class QualityGuardAgent(Agent):
    """Inspect the rendered reel for visual quality issues (automated self-check)."""

    name = "quality_guard"
    skills = [{"id": "check-quality", "name": "Check Quality",
               "description": "Automated visual quality check on the rendered reel."}]

    def run(self, ctx: StepContext, reel_ref, *, num_frames: int = 5) -> dict:
        import cv2
        import numpy as np

        store = ctx.assets
        reel_path = str(store.get_local(reel_ref.asset_id, ctx.tenant_id))

        # Extract N frames evenly across the video
        duration = self._probe_duration(reel_path)
        if not duration:
            return {"score": 0.5, "issues": [{"severity": "critical", "category": "render",
                    "detail": "could not probe reel duration"}], "frames_checked": 0}

        frames = []
        for i in range(num_frames):
            t = duration * (i + 0.5) / num_frames
            frame = self._extract_frame(reel_path, t)
            if frame is not None:
                frames.append((t, frame))

        if not frames:
            return {"score": 0.3, "issues": [{"severity": "critical", "category": "render",
                    "detail": "could not extract any frames"}], "frames_checked": 0}

        issues = []
        for t, frame in frames:
            h, w = frame.shape[:2]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

            # 1. Sharpness (Laplacian variance)
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if sharpness < _SHARPNESS_MIN:
                issues.append({"severity": "warning", "category": "blur",
                               "detail": f"low sharpness ({sharpness:.0f})", "frame_s": round(t, 1)})

            # 2. Caption overlap: check the lower-third for anomalous pixel density.
            # Multiple overlapping text layers → very high contrast density in the caption zone.
            caption_zone = gray[int(h * 0.70):int(h * 0.90), :]
            caption_edges = cv2.Canny(caption_zone, 50, 150)
            edge_density = float(np.count_nonzero(caption_edges)) / caption_edges.size
            if edge_density > 0.15:  # >15% edges in caption zone = likely overlap
                issues.append({"severity": "critical", "category": "caption_overlap",
                               "detail": f"high edge density in caption zone ({edge_density:.1%}) — "
                                         f"likely overlapping text layers",
                               "frame_s": round(t, 1)})

            # 3. Saturation (cartoonish check)
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            mean_sat = float(hsv[:, :, 1].mean()) / 255.0
            if mean_sat > _SATURATION_MAX:
                issues.append({"severity": "warning", "category": "saturation",
                               "detail": f"over-saturated ({mean_sat:.1%}) — may look cartoonish/AI-generated",
                               "frame_s": round(t, 1)})

            # 4. Dark frame
            brightness = float(gray.mean())
            if brightness < 20:
                issues.append({"severity": "critical", "category": "dark",
                               "detail": f"very dark frame (brightness={brightness:.0f})",
                               "frame_s": round(t, 1)})

        critical = [i for i in issues if i["severity"] == "critical"]
        score = max(0.0, 1.0 - 0.15 * len(issues) - 0.3 * len(critical))

        report = {"score": round(score, 2), "issues": issues, "frames_checked": len(frames)}
        if issues:
            log.warning("quality.issues_found", score=score, count=len(issues),
                        critical=len(critical),
                        categories=[i["category"] for i in issues])
        else:
            log.info("quality.pass", score=score, frames=len(frames))
        return report

    def _probe_duration(self, path: str) -> float | None:
        try:
            out = subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", path], timeout=15).decode().strip()
            return float(out) if out else None
        except Exception:  # noqa: BLE001
            return None

    def _extract_frame(self, path: str, at_s: float):
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at_s:.2f}",
                 "-i", path, "-frames:v", "1", tmp.name],
                check=True, timeout=15, capture_output=True)
            import cv2
            frame = cv2.imread(tmp.name)
            return frame
        except Exception:  # noqa: BLE001
            return None
        finally:
            Path(tmp.name).unlink(missing_ok=True)
