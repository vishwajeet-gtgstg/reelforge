"""Agent base + execution context.

In Phase 0 the control plane runs agents IN-PROCESS (the orchestrator calls
agent.run(...) directly). The ``reelforge.a2a`` package adapts these same classes
into real A2A AgentExecutors behind agent cards — so the same logic runs whether
local or distributed. Agents are STATELESS; all durable state is the Job + asset
store + tenant DB.

Each agent exposes:
  - ``name`` (kebab-case, matches its A2A skill id and agent card)
  - ``skills`` (list of skill dicts for the agent card)
  - ``run(...)`` (typed inputs -> typed outputs; calls providers via the registry)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from reelforge.core.config import Settings
from reelforge.data.store import AssetStore
from reelforge.providers.registry import ProviderRegistry


@dataclass
class StepContext:
    """Per-Job execution context handed to every agent."""

    registry: ProviderRegistry
    assets: AssetStore
    settings: Settings
    tenant_id: str = "self"
    channel_id: str = ""
    job_id: str = ""
    tenant_store: object | None = None  # for profile load/persist (retention loop)


class Agent:
    """Base class. Subclasses set ``name``/``skills`` and implement ``run``."""

    name: str = "agent"
    skills: list[dict[str, Any]] = []

    def card(self) -> dict[str, Any]:
        """Minimal A2A agent-card fragment (full card built in reelforge.a2a)."""
        return {
            "name": self.name,
            "description": (self.__doc__ or "").strip().split("\n")[0][:160],
            "version": "0.0.1",
            "capabilities": {"streaming": False, "pushNotifications": False},
            "defaultInputModes": ["application/json"],
            "defaultOutputModes": ["application/json"],
            "skills": self.skills,
        }
