---
name: reelforge-publish-dryrun
description: Validate a ReelForge publish without posting anywhere. Build a PublishRequest per target platform, run the real platform validation rules and the DryRunPublisher, diff the rendered payload against golden expectations, and confirm zero real API calls were made.
---

# reelforge:publish-dryrun

Validate publishing end-to-end with zero real API calls.

## Procedure
1. Ensure `REELFORGE__SAFETY__DRY_RUN=true` (Phase 0 default) — `DryRunPublisher` is the
   only publisher selectable under it.
2. Have a completed Job (or build a `PublishRequest` directly): reel AssetRef (with
   width/height/duration from the manifest), thumb AssetRef, Snippet (title/desc/tags),
   platform, privacy, hook/body.
3. For each target platform: `Publisher.validate()` → expect real-rule issues surfaced
   (YT non-9:16, IG >90s, IG internal `asset://` uri, etc.) as warnings/errors, with NO post.
4. `DryRunPublisher.publish()` → writes `data/fileserver_public/dryrun/<id>.json`
   (rendered YT description / IG caption + validation notes).
5. Confirm zero network egress: `SAFETY__DRY_RUN=true` guarantees it; optionally
   `pytest tests/unit/test_publish.py`.
6. To validate templating visually, inspect the `rendered_text` field in the payload JSON.

## When to use
Before Phase 5 real publishing, and any time you change caption/description templating or
platform rules — to catch regressions without spending quota or risking a real post.
