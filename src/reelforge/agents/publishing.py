"""Publishing agents: thin wrappers over the publish layer (select_publisher).

Two agents (one per platform) so each can get its own A2A card/skill and be scaled
independently. Both delegate to select_publisher(), which returns the DryRunPublisher
in Phase 0 (or whenever dry_run / not-yet-approved) and the real adapter in Phase 5.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import PublishRequest, PublishResult
from reelforge.publish.selector import select_publisher


class PublishingYouTubeAgent(Agent):
    name = "publishing_youtube"
    skills = [{"id": "publish-youtube", "name": "Publish YouTube", "description": "Upload a Short/long-form to YouTube."}]

    def run(self, ctx: StepContext, post: PublishRequest, *, app_review_state: str = "approved") -> PublishResult:
        post.platform = "youtube"
        pub = select_publisher(post, settings=ctx.settings, app_review_state=app_review_state)
        return pub.publish(post, tenant_id=ctx.tenant_id)


class PublishingInstagramAgent(Agent):
    name = "publishing_instagram"
    skills = [{"id": "publish-instagram", "name": "Publish Instagram", "description": "Publish a Reel to Instagram (2-step)."}]

    def run(self, ctx: StepContext, post: PublishRequest, *, app_review_state: str = "not_required") -> PublishResult:
        post.platform = "instagram"
        pub = select_publisher(post, settings=ctx.settings, app_review_state=app_review_state)
        return pub.publish(post, tenant_id=ctx.tenant_id)
