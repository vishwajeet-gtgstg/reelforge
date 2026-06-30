"""A2A (Agent2Agent) layer.

cards.py is dependency-free and builds spec-v1.0 agent cards (always available).
server.py wires real A2A serving via the official ``a2a-sdk`` when the ``serve``
extra is installed (``uv sync --extra serve``); otherwise it falls back to serving
the card + a JSON-RPC stub via the stdlib so discovery always works.

Phase 0 execution runs in-process via the orchestrator; per-agent A2A task
execution (each agent as its own process) is layered in from Phase 1.
"""

from reelforge.a2a.cards import ALL_AGENT_NAMES, build_agent_card, build_all_cards

__all__ = ["build_agent_card", "build_all_cards", "ALL_AGENT_NAMES"]
