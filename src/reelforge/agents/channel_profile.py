"""Channel profile agent: learn a per-channel style profile from retention + feedback,
and expose it so clip discovery can bias toward what holds THIS channel's audience.

Phase 0: derive a simple profile from a retention snapshot (e.g., shorten the hook
if the curve shows a steep early drop; keep the CTA length if the tail holds).
Phase 6: weight many snapshots + like/dislike feedback + top hooks via the LLM.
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
        # Phase 6 loads a persisted profile; Phase 0 returns the default.
        return ChannelProfile(channel_id=channel_id)

    def update(self, ctx: StepContext, profile: ChannelProfile, snapshot, feedback=None) -> ChannelProfile:
        curve = snapshot.curve if snapshot else []
        if curve:
            early = curve[1].watch_ratio if len(curve) > 1 else 1.0
            # Steep early drop -> push for a shorter, punchier hook.
            if early < 0.85:
                profile.avg_hook_len_ms = min(profile.avg_hook_len_ms, 2000)
            tail = curve[-1].watch_ratio
            # Strong tail hold -> the CTA lands; keep current durations.
            if tail > 0.5:
                profile.target_durations_ms = profile.target_durations_ms or [30000, 45000]
        profile.version += 1
        profile.updated_at = datetime.now(timezone.utc)
        return profile
