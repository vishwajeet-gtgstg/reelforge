"""Feedback intake + processor: operator quality feedback → categorized, actionable records.

Operators drop free-text feedback (e.g. "the framing cuts off text", "reels are too short",
"no song"). The intake auto-categorizes it; the processor maps each category to the fix that's
already in place (or flags it for human review) and marks it processed. The AutomationLoop runs
the processor at the start of every cycle, so feedback is continuously welcomed and acted on.

CLI: ``reelforge agent feedback --text "…" [--reel ID] [--severity medium|high]``,
      ``reelforge agent feedback --list``, ``reelforge agent feedback --process``.
"""

from __future__ import annotations

from reelforge.core.logging import get_logger

log = get_logger("reelforge.control.feedback")

# Free-text keyword → quality category.
_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "framing": ["crop", "cut off", "cropped", "framing", "aspect", "letterbox", "side", "zoom"],
    "duration": ["short", "too short", "length", "too long", "duration", "ends early", "quick"],
    "audio": ["silent", "no sound", "no music", "no audio", "volume", "audio", "muted", "inaudible",
              "can't hear", "not audible", "low music", "clear audio"],
    "recency": ["old", "outdated", "classic", "dated", "old video", "old song", "current", "trend"],
    "copyright": ["copyright", "strike", "claimed", "content id", "takedown", "rights"],
    "intro": ["logo", "intro", "banner", "yash raj", "title card", "skip the start"],
    "engagement": ["boring", "not engaging", "engagement", "dull", "bland", "bad"],
    "caption": ["caption", "subtitle", "unreadable", "spelling", "text overlay"],
    "hd": ["hd", "high def", "quality", "resolution", "pixelated", "blurry", "low quality", "720",
           "small video", "not hd"],
    "hook": ["hook", "chorus", "drop", "trending section", "start of song", "tune", "playable song"],
    "content": ["meaningful", "random", "makes sense", "relevant", "story", "not meaningful"],
}

# Category → the fix/action currently in place (so each piece of feedback is acknowledged with
# what was done about it). Update this table whenever a quality fix ships.
_ACTIONS: dict[str, str] = {
    "framing": "Blur-fill reframing is active — full 16:9 scene visible, nothing hard-cropped.",
    "duration": "cut_at_beats fills the target (~30s); render_reel -t enforces it as an output option.",
    "audio": "Scene dialogue/content kept clear (loudnorm -14) + song as a LOW bed (vol 0.22) from its hook.",
    "recency": "TMDB discovery filtered to 2023+ popularity (current films, not classics).",
    "intro": "First 2.5s of the trailer trimmed (studio logos/intro skipped).",
    "engagement": "Cut offset to the scene's most energetic window; retention loop tunes hooks/duration.",
    "caption": "Captions rendered as large word-karaoke PNG overlays (Hinglish/Roman).",
    "copyright": "FLAGGED for review: mashup re-uses copyrighted clips. Switch to generate (original) once fal.ai topped up.",
    "hd": "Trailers downloaded at 1080p; reels render at 1080x1920 (HD).",
    "hook": "Song starts at its loudest/hook section (librosa energy peak), not the intro tune.",
    "content": "Cut offset to the scene's most energetic ~30s window (meaningful, not the slow start).",
}


def categorize(text: str) -> list[str]:
    """Map free-text feedback to one or more quality categories."""
    t = (text or "").lower()
    cats = [c for c, kws in _CATEGORY_KEYWORDS.items() if any(k in t for k in kws)]
    return cats or ["uncategorized"]


class FeedbackIntake:
    """Stores operator feedback and processes open items into acknowledged actions."""

    def __init__(self, tenant_store=None, settings=None) -> None:
        from reelforge.core.config import load_config
        from reelforge.tenant.store import get_tenant_store

        self.settings = settings or load_config()
        self.ts = tenant_store or get_tenant_store(self.settings)

    def add(self, text: str, *, reel_id: str = "", severity: str = "medium") -> dict:
        cats = categorize(text)
        fid = self.ts.add_feedback(
            tenant_id="self", text=text, category=",".join(cats),
            severity=severity, reel_id=reel_id)
        log.info("feedback.added", id=fid, category=cats, severity=severity)
        return {"feedback_id": fid, "categories": cats, "severity": severity}

    def list_open(self) -> list[dict]:
        return self.ts.list_feedback("self", status="open")

    def process(self) -> dict:
        """Map each open feedback item to its fix-in-place (or 'needs review') and close it."""
        open_items = self.list_open()
        processed = 0
        needs_review = 0
        for item in open_items:
            cats = [c for c in (item.get("category") or "").split(",") if c]
            actions = [f"{c}: {_ACTIONS.get(c, 'no mapped fix yet')}" for c in cats]
            needs_human = bool({"copyright", "uncategorized"} & set(cats))
            action_text = " | ".join(actions) + (" | NEEDS HUMAN REVIEW." if needs_human else "")
            self.ts.update_feedback(
                item["feedback_id"],
                status="review" if needs_human else "processed",
                action_taken=action_text)
            processed += 1
            needs_review += 1 if needs_human else 0
        if processed:
            log.info("feedback.processed", count=processed, needs_review=needs_review)
        return {"processed": processed, "needs_review": needs_review}
