"""Unit tests for platform validation rules + DryRunPublisher."""

from reelforge.core.config import load_config
from reelforge.core.types import AssetRef, PublishRequest, Snippet
from reelforge.publish.dryrun import DryRunPublisher
from reelforge.publish.rules import validate_instagram, validate_youtube


def _post(*, platform, duration_ms=45_000, w=1080, h=1920, uri="asset://x", caption="x" * 10) -> PublishRequest:
    return PublishRequest(
        reel_ref=AssetRef(asset_id="r" * 64, tenant_id="self", kind="reel", mime="video/mp4",
                          width=w, height=h, duration_ms=duration_ms, uri=uri),
        snippet=Snippet(title="T", description=caption, tags=["reels"]),
        platform=platform,
    )


def test_youtube_accepts_9_16_short():
    issues = validate_youtube(_post(platform="youtube"))
    assert not [i for i in issues if i.severity == "error"]


def test_youtube_warns_when_not_portrait():
    issues = validate_youtube(_post(platform="youtube", w=1920, h=1080))
    assert any(i.field == "dimensions" for i in issues)


def test_instagram_rejects_too_long():
    issues = validate_instagram(_post(platform="instagram", duration_ms=120_000))
    assert any(i.field == "duration" for i in issues)


def test_instagram_warns_on_internal_uri():
    issues = validate_instagram(_post(platform="instagram"))
    assert any(i.field == "uri" for i in issues)


def test_dryrun_publisher_writes_payload_no_api():
    pub = DryRunPublisher(load_config())
    res = pub.publish(_post(platform="youtube"), tenant_id="self")
    assert res.status == "dryrun" and res.external_id
    # The payload file exists on disk.
    from pathlib import Path

    s = load_config()
    payload = Path(s.paths.fileserver_public) / "dryrun" / f"{res.external_id}.json"
    assert payload.exists()
