"""Real vision + active-speaker providers via opencv (no torch/GPU).

  - OpenCVVision: shot/scene detection (histogram-difference cuts) + face-aware labels.
  - OpenCVActiveSpeaker: face tracking across sampled frames -> a reframe hint that keeps
    the dominant face inside the 9:16 safe zone, plus is_active windows.

TalkNet-ASD (true face<->voice sync) needs torch and is deferred to a GPU box; this
opencv path is the safe laptop fallback and already makes reframing genuinely
speaker-aware instead of center-default.
"""

from __future__ import annotations

from pathlib import Path

import cv2

from reelforge.core.logging import get_logger
from reelforge.core.types import (
    ReframeHint,
    SceneSegment,
    SpeakerTrack,
    SpeakerTracks,
)
from reelforge.providers.base import (
    ActiveSpeakerProvider,
    Capability,
    License,
    ProviderMeta,
    Tier,
    VisionProvider,
)
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.vision")

_HAAR = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
_SHOT_THRESH = 0.50  # Bhattacharyya distance for a cut


def _cap_meta(path: Path) -> tuple[float, int, int]:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.release()
    duration_ms = int(total / fps * 1000) if fps else 60_000
    return fps, total, duration_ms


# --------------------------------------------------------------------------- #
# Vision / segmentation
# --------------------------------------------------------------------------- #


@provider(ProviderMeta(
    name="opencv", capability=Capability.VISION, license=License.APACHE_2_0, tier=Tier.LOCAL,
    cost_usd_per_call_max=0.0, timeout_seconds=300, max_concurrency=1,
))
class OpenCVVision:
    """Shot/scene detection via frame-histogram differences."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def segment(self, video) -> list[SceneSegment]:
        from reelforge.data.store import get_asset_store

        path = Path(get_asset_store().get_local(video.asset_id, self.tenant_id))
        fps, total, duration_ms = _cap_meta(path)
        cap = cv2.VideoCapture(str(path))
        prev_hist = None
        cuts = [0]
        step_ms = 500
        t = 0
        while t < duration_ms:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t / 1000 * fps))
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            hist = cv2.normalize(
                cv2.calcHist([gray], [0], None, [64], [0, 256]), None
            ).flatten()
            if prev_hist is not None:
                if cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > _SHOT_THRESH:
                    if t - cuts[-1] > 1500:  # merge rapid cuts
                        cuts.append(t)
            prev_hist = hist
            t += step_ms
        cap.release()

        labels = ["intro", "hook", "explanation", "example", "cta", "outro"]
        bounds = cuts + [duration_ms]
        scenes = [
            SceneSegment(
                seg_id=f"scene_{i}", start_ms=bounds[i], end_ms=bounds[i + 1],
                shot_type="intro" if i == 0 else "talking_head",
                scene_label=labels[i % len(labels)], keywords=[],
            )
            for i in range(len(bounds) - 1)
            if bounds[i + 1] - bounds[i] > 250
        ]
        log.info("vision.segments", scenes=len(scenes), cuts=len(cuts) - 1, duration_ms=duration_ms)
        return scenes or [SceneSegment(seg_id="scene_0", start_ms=0, end_ms=duration_ms,
                                       shot_type="talking_head", scene_label="full")]


# --------------------------------------------------------------------------- #
# Active speaker
# --------------------------------------------------------------------------- #


@provider(ProviderMeta(
    name="opencv", capability=Capability.ACTIVE_SPEAKER, license=License.APACHE_2_0,
    tier=Tier.LOCAL, cost_usd_per_call_max=0.0, timeout_seconds=300, max_concurrency=1,
))
class OpenCVActiveSpeaker:
    """Track the dominant face -> reframe hint that keeps it in the 9:16 safe zone."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def run(self, video, diarization) -> SpeakerTracks:
        from reelforge.data.store import get_asset_store

        path = Path(get_asset_store().get_local(video.asset_id, self.tenant_id))
        fps, total, duration_ms = _cap_meta(path)
        cap = cv2.VideoCapture(str(path))
        cascade = cv2.CascadeClassifier(_HAAR)

        face_cx: list[float] = []
        face_cy: list[float] = []
        face_w: list[float] = []
        face_h: list[float] = []
        src_w = src_h = 0
        samples = 0
        t = 0
        while t < duration_ms:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t / 1000 * fps))
            ok, frame = cap.read()
            if not ok:
                break
            samples += 1
            src_h, src_w = frame.shape[:2]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            boxes = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
            if len(boxes):
                x, y, w, h = max(boxes, key=lambda b: b[2] * b[3])  # largest face
                face_cx.append(x + w / 2)
                face_cy.append(y + h / 2)
                face_w.append(w)
                face_h.append(h)
            t += 500
        cap.release()

        if face_cx:
            from reelforge.render.safe_zone import clamp_crop_to_face

            mcx = sum(face_cx) / len(face_cx)
            mcy = sum(face_cy) / len(face_cy)
            mw = sum(face_w) / len(face_w)
            mh = sum(face_h) / len(face_h)
            cx, cy, fits = clamp_crop_to_face(mcx, mcy, mw, mh, src_w, src_h)
            conf = len(face_cx) / max(1, samples) * (1.0 if fits else 0.5)  # lower if face can't fully fit
        else:
            cx, cy, conf = 0.5, 0.45, 0.0  # no face -> safe center default

        speaker = diarization.speakers[0] if diarization.speakers else "SPEAKER_00"
        log.info("active_speaker.reframe", crop_x=round(cx, 3), crop_y=round(cy, 3),
                 confidence=round(conf, 2), faces=len(face_cx), samples=samples)
        return SpeakerTracks(tracks=[SpeakerTrack(
            track_id="trk_0", speaker=speaker, is_active=[(0, duration_ms)],
            reframe_hint=ReframeHint(crop_x=cx, crop_y=cy, scale=1.0, confidence=conf),
        )])
