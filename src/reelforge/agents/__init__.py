"""Agent layer: typed executors for every pipeline stage.

Phase 0 runs these in-process via the orchestrator (reelforge.control). The
reelforge.a2a package adapts the same classes into real A2A AgentExecutors behind
agent cards. All agents are STATELESS; durable state lives in the Job + asset store.
"""

from reelforge.agents.active_speaker import ActiveSpeakerAgent
from reelforge.agents.avatar import AvatarAgent
from reelforge.agents.base import Agent, StepContext
from reelforge.agents.broll import BrollAgent
from reelforge.agents.channel_profile import ChannelProfileAgent
from reelforge.agents.clip_discovery import ClipDiscoveryAgent
from reelforge.agents.generation_composition import GenerationCompositionAgent
from reelforge.agents.ingestion import IngestionAgent
from reelforge.agents.publishing import PublishingInstagramAgent, PublishingYouTubeAgent
from reelforge.agents.reel_composition import ReelCompositionAgent
from reelforge.agents.retention_analytics import RetentionAnalyticsAgent
from reelforge.agents.review_gateway import ReviewDecision, ReviewGatewayAgent
from reelforge.agents.scriptwriter import ScriptwriterAgent
from reelforge.agents.segmentation import SegmentationAgent
from reelforge.agents.thumbnail import ThumbnailAgent
from reelforge.agents.transcription import TranscriptionAgent
from reelforge.agents.trend_research import TrendResearchAgent
from reelforge.agents.virality_scorer import ViralityScorerAgent
from reelforge.agents.voiceover import VoiceoverAgent

# Registry of agent name -> class (used by the A2A serving layer + orchestrator).
AGENTS = {
    "ingestion": IngestionAgent,
    "transcription": TranscriptionAgent,
    "active_speaker": ActiveSpeakerAgent,
    "segmentation": SegmentationAgent,
    "clip_discovery": ClipDiscoveryAgent,
    "virality_scorer": ViralityScorerAgent,
    "reel_composition": ReelCompositionAgent,
    "thumbnail": ThumbnailAgent,
    "review_gateway": ReviewGatewayAgent,
    "publishing_youtube": PublishingYouTubeAgent,
    "publishing_instagram": PublishingInstagramAgent,
    "retention_analytics": RetentionAnalyticsAgent,
    "channel_profile": ChannelProfileAgent,
    # generation-from-scratch pipeline
    "trend_research": TrendResearchAgent,
    "scriptwriter": ScriptwriterAgent,
    "voiceover": VoiceoverAgent,
    "avatar": AvatarAgent,
    "broll": BrollAgent,
    "generation_composition": GenerationCompositionAgent,
}

__all__ = [
    "Agent",
    "StepContext",
    "ReviewDecision",
    "IngestionAgent",
    "TranscriptionAgent",
    "ActiveSpeakerAgent",
    "SegmentationAgent",
    "ClipDiscoveryAgent",
    "ViralityScorerAgent",
    "ReelCompositionAgent",
    "ThumbnailAgent",
    "ReviewGatewayAgent",
    "PublishingYouTubeAgent",
    "PublishingInstagramAgent",
    "RetentionAnalyticsAgent",
    "ChannelProfileAgent",
    "AGENTS",
]
