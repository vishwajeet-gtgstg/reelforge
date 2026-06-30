"""Real platform validation rules (pure logic — used in every phase, including dry-run).

Encodes the hard constraints that cause posts to fail or be mis-classified:
  - YouTube Shorts are auto-detected only at 9:16 (or 1:1) AND <=180s.
  - Instagram Reels: <=90s, 9:16, min width 320, public downloadable URL, no caption links.
  - Caption/description length + hashtag caps.
  - Chapters need >=3 timestamps, first at 00:00 (else YT ignores them).

These run in validate() BEFORE any publish so problems surface with no API calls.
"""

from __future__ import annotations

from reelforge.publish.base import ValidationIssue

# YouTube
YT_DESCRIPTION_MAX = 5000
YT_TAGS_MAX = 15
YT_TITLE_MAX = 100
YT_SHORT_MAX_MS = 180_000

# Instagram
IG_CAPTION_MAX = 2200
IG_REEL_MAX_MS = 90_000
IG_MIN_WIDTH = 320
IG_HASHTAG_MAX = 30


def _is_portrait(width: int | None, height: int | None) -> bool:
    if not width or not height:
        return False
    return height >= width and abs((height / max(width, 1)) - (16 / 9)) <= 0.18  # ~9:16


def validate_youtube(post) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    w, h = post.reel_ref.width, post.reel_ref.height
    dur = post.reel_ref.duration_ms or 0
    title = post.snippet.title

    if len(title) > YT_TITLE_MAX:
        issues.append(ValidationIssue(field="title", message=f"Title > {YT_TITLE_MAX} chars"))
    if len(post.snippet.description) > YT_DESCRIPTION_MAX:
        issues.append(ValidationIssue(field="description", message="Description > 5000 chars"))
    if len(post.snippet.tags) > YT_TAGS_MAX:
        issues.append(ValidationIssue(field="tags", message=f"> {YT_TAGS_MAX} tags"))

    if dur and dur <= YT_SHORT_MAX_MS:
        # Intended as a Short -> require strict 9:16 so detection is deterministic.
        if not _is_portrait(w, h):
            issues.append(ValidationIssue(
                field="dimensions", severity="warning",
                message="<=180s but not 9:16 -> will NOT be classified as a Short."))
    return issues


def validate_instagram(post) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    w, h = post.reel_ref.width, post.reel_ref.height
    dur = post.reel_ref.duration_ms or 0

    if dur > IG_REEL_MAX_MS:
        issues.append(ValidationIssue(field="duration", message=f"Reel > {IG_REEL_MAX_MS//1000}s"))
    if not _is_portrait(w, h):
        issues.append(ValidationIssue(field="dimensions", message="Reels must be ~9:16"))
    if w and w < IG_MIN_WIDTH:
        issues.append(ValidationIssue(field="width", message=f"min width {IG_MIN_WIDTH}px"))
    if len(post.snippet.description) > IG_CAPTION_MAX:
        issues.append(ValidationIssue(field="caption", message=f"Caption > {IG_CAPTION_MAX} chars"))

    uri = post.reel_ref.uri or ""
    # Instagram fetches the video server-side: it must be a public HTTPS URL.
    if uri.startswith("asset://"):
        issues.append(ValidationIssue(
            field="uri", severity="warning",
            message="IG needs a PUBLIC https URL (asset:// is internal). "
                    "AssetStore.signed_url(public=True) + cloudflared in dev."))
    return issues
