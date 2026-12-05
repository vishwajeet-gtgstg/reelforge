"""Live clip markers (the live cut-list).

Sources append markers while streaming (OBS hotkey via obs_remote.mjs, local CLI,
future Telegram /clip → tunnel). Post-run, wall-clock markers are mapped to VOD
offsets using the stream start time; offset markers are used directly.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.markers")

_REPO = Path(__file__).resolve().parents[3]
MARKERS_PATH = _REPO / "data/stream/markers.jsonl"


def add_marker(offset_s: float | None, note: str, source: str) -> None:
    MARKERS_PATH.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "wall_ts": datetime.now(timezone.utc).isoformat(),
        "offset_s": offset_s,
        "note": (note or "")[:200],
        "source": source,
    }
    with MARKERS_PATH.open("a") as f:
        f.write(json.dumps(row) + "\n")
    log.info("marker.added", offset_s=offset_s, source=source, note=row["note"][:60])


def _rows() -> list[dict]:
    if not MARKERS_PATH.exists():
        return []
    out = []
    for ln in MARKERS_PATH.read_text(errors="replace").splitlines():
        try:
            out.append(json.loads(ln))
        except Exception:  # noqa: BLE001
            continue
    return out


def markers_detailed(vod_id: str, stream_start_iso: str | None,
                     duration_s: int) -> list[tuple[int, str]]:
    """[(offset_ms, label)] — label = "source: note". Wall-clock markers need stream_start."""
    out: list[tuple[int, str]] = []
    for r in _rows():
        off = r.get("offset_s")
        if off is None:
            if not stream_start_iso:
                continue
            try:
                start = datetime.fromisoformat(stream_start_iso.replace("Z", "+00:00"))
                wall = datetime.fromisoformat(r["wall_ts"].replace("Z", "+00:00"))
                off = (wall - start).total_seconds()
            except Exception:  # noqa: BLE001
                continue
        if off is not None and 0 <= off <= max(1, duration_s):
            label = f"{r.get('source', 'marker')}: {r.get('note', '')}".strip(": ")
            out.append((int(off * 1000), label[:70]))
    log.info("markers.detailed", vod=vod_id, n=len(out))
    return out


def markers_for(vod_id: str, stream_start_iso: str | None, duration_s: int) -> list[int]:
    """Marker offsets in ms for one VOD (see markers_detailed for labels)."""
    return [ms for ms, _ in markers_detailed(vod_id, stream_start_iso, duration_s)]


def cli() -> None:
    import argparse
    import sys

    argv = sys.argv[1:]
    if argv and argv[0] == "clip":  # allow `live_markers clip "note" [offset]` subcommand form
        argv = argv[1:]
    ap = argparse.ArgumentParser(prog="live_markers", description="mark a clip moment NOW")
    ap.add_argument("note", help="what happened")
    ap.add_argument("offset_s", nargs="?", type=float, default=None,
                    help="optional explicit offset into the stream (seconds)")
    a = ap.parse_args(argv)
    add_marker(a.offset_s, a.note, source="cli")
    print(f"MARKED {'offset=' + str(a.offset_s) if a.offset_s is not None else 'wall-clock'} :: {a.note}")


if __name__ == "__main__":
    cli()
