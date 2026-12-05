"""Human-approval gate state for stream clips (run_dir/approvals.json)."""

from __future__ import annotations

import json
from pathlib import Path

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.approval")


def _path(run_dir: Path) -> Path:
    return Path(run_dir) / "approvals.json"


def read_approvals(run_dir: Path) -> dict:
    p = _path(run_dir)
    if not p.exists():
        return {"approved": {}, "titles": {}}
    try:
        data = json.loads(p.read_text() or "{}")
        return {"approved": data.get("approved", {}), "titles": data.get("titles", {})}
    except Exception:  # noqa: BLE001
        return {"approved": {}, "titles": {}}


def set_approval(run_dir: Path, indexes: list[int], titles: dict[int, str] | None = None) -> None:
    state = read_approvals(run_dir)
    for i in indexes:
        state["approved"][str(int(i))] = True
    for i, t in (titles or {}).items():
        state["titles"][str(int(i))] = t
    _path(run_dir).parent.mkdir(parents=True, exist_ok=True)
    _path(run_dir).write_text(json.dumps(state, indent=2))
    log.info("approval.set", approved=sorted(state["approved"]), titles=list(state["titles"]))


def is_approved(run_dir: Path, idx: int) -> bool:
    return bool(read_approvals(run_dir)["approved"].get(str(int(idx))))
