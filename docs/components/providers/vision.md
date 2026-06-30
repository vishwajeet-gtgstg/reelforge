---
id: providers-vision
kind: provider
status: done
phase: 2
depends_on: [data_plane]
config_keys: [REELFORGE__PROVIDERS__VISION, REELFORGE__PROVIDERS__ACTIVE_SPEAKER]
contract: {input: [AssetRef(video), Diarization], output: [SceneSegment, SpeakerTracks]}
acceptance_tests: [tests/unit/test_vision_real.py]
---

# Providers: Vision + Active-Speaker (opencv)

## Purpose
Real, torch-free computer vision for the laptop:
- **OpenCVVision** (`vision=opencv`) — shot/scene detection via frame-histogram
  differences (Bhattacharyya distance > threshold = cut) -> `SceneSegment[]`.
- **OpenCVActiveSpeaker** (`active_speaker=opencv`) — samples frames every 0.5s, runs the
  Haar frontal-face cascade, picks the largest face, and averages its position into a
  `reframe_hint{crop_x, crop_y, confidence}` that keeps the speaker in the 9:16 safe zone.
  If no face is found, falls back to a safe center default (crop_x=0.5, crop_y=0.45).

## License
opencv-python = Apache-2.0. Allowed by the registry.

## Config
```toml
[providers]
vision = "opencv"
active_speaker = "opencv"
```

## Edge Cases
1. **No face** (animation/screen recording) -> confidence 0, center default; render still works.
2. **Multi-cam / hard cuts** -> shot detection splits scenes; face track takes the dominant (largest) face.
3. **Long video** -> samples at 500ms intervals via `CAP_PROP_POS_FRAMES` seek (not every frame).
4. **TalkNet-ASD** (true face↔voice sync) needs torch -> Phase 2.2 on a GPU box; opencv is the laptop fallback.

## Swap path
`vision = "opencv-mediapipe"` (MediaPipe face mesh) or a cloud vision API — same Protocols.

## Build / Acceptance
`src/reelforge/providers/vision_opencv.py`. Tests assert valid scenes + reframe in [0,1].
