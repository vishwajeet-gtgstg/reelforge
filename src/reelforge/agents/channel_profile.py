"""Channel profile agent: learn a per-channel style profile from retention + feedback,
and expose it so clip discovery can bias toward what holds THIS channel's audience.

Phase 6: profiles are PERSISTED (tenant store). read() loads the learned profile (or a
sensible default on cold start); update() is data-driven from the retention curve
(steep early drop -> shorter clips; strong tail hold -> allow longer) and the orchestrator
persists the result so the next job's clip discovery is biased by it.
"""

from __future__ import annotations

from datetime import datetime, timezone

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import ChannelProfile


class ChannelProfileAgent(Agent):
    """Learn/update the per-channel style profile; read it for clip discovery."""

    name = "channel_profile"
    skills = [
        {"id": "update-profile", "name": "Update Profile", "description": "Learn style from retention + feedback."},
        {"id": "read-profile", "name": "Read Profile", "description": "Return the current channel profile."},
    ]

    def read(self, ctx: StepContext, channel_id: str) -> ChannelProfile:
        store = getattr(ctx, "tenant_store", None)
        if store is not None:
            persisted = store.get_profile(channel_id)
            if persisted:
                return persisted
        return ChannelProfile(channel_id=channel_id)

    def update(self, ctx: StepContext, profile: ChannelProfile, snapshot, feedback=None) -> ChannelProfile:
        curve = snapshot.curve if snapshot else []
        if curve:
            early = curve[1].watch_ratio if len(curve) > 1 else 1.0
            tail = curve[-1].watch_ratio if curve else 1.0
            # Steep early drop -> viewers bounce on long intros: prefer shorter, punchier clips.
            if early < 0.7:
                profile.target_durations_ms = [15000, 25000, 35000]
                profile.avg_hook_len_ms = min(profile.avg_hook_len_ms, 2000)
            # Strong tail hold -> the body/CTA lands: allow longer clips.
            elif tail > 0.5:
                profile.target_durations_ms = [30000, 45000, 60000]
            else:
                profile.target_durations_ms = [20000, 35000, 45000]
        profile.version = int(profile.version or 1) + 1
        profile.updated_at = datetime.now(timezone.utc)
        return profile
