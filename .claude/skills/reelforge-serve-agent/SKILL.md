---
name: reelforge-serve-agent
description: Run a ReelForge agent as its own A2A process. Start the server, confirm it serves a valid v1.0 agent card at /.well-known/agent-card.json, and (if the serve extra is installed) verify the JSON-RPC SendMessage round-trip.
---

# reelforge:serve-agent

Serve one agent over A2A (discovery + transport).

## Procedure
1. (Once) `uv sync --extra serve` to get `a2a-sdk` + starlette + uvicorn (full A2A).
   Without it, ReelForge falls back to a stdlib card-only server (discovery still works).
2. `uv run reelforge serve <agent> --port <p> --host 127.0.0.1`
   (agent ∈ `a2a/cards.py::ALL_AGENT_NAMES`, e.g. `clip_discovery`, `orchestrator`).
3. Verify the card:
   `curl -s http://127.0.0.1:<p>/.well-known/agent-card.json | jq '{name,protocolVersion,skills:[.skills[].id]}'`
4. (With SDK) verify a round-trip: POST a `SendMessage` to `/a2a`, expect an agent Message
   back; or `SubscribeToTask` via SSE.
5. Card content comes from the agent's `card()` method (`src/reelforge/agents/<...>.py`)
   via `a2a/cards.py`. Edit skills/description there.

## Notes
Phase 0 executor is a transport-ack; Phase 1 replaces it with per-agent `agent.run()`
execution over A2A (streaming + push notifications).
