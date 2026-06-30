"""Build A2A v1.0 agent cards (dependency-free).

Spec highlights (verified, see docs/components/subsystems/a2a.md):
  - Card served at /.well-known/agent-card.json
  - supportedInterfaces[] ({url, protocolBinding, protocolVersion}); first = preferred
  - capabilities {streaming, pushNotifications, extendedAgentCard}
  - skills[] {id, name, description, tags, examples}
  - JSON-RPC methods: SendMessage / SendStreamingMessage / GetTask / SubscribeToTask ...
  - Parts (no kind discriminator): TextPart{text}, DataPart{data,mediaType},
    FilePart{uri|raw, filename, mediaType}; media >256KiB MUST be FilePart{uri}.
"""

from __future__ import annotations

from reelforge.agents import AGENTS


def build_agent_card(name: str, *, base_url: str = "http://127.0.0.1:7000") -> dict:
    if name not in AGENTS:
        raise KeyError(f"Unknown agent '{name}'. Known: {sorted(AGENTS)}")
    inst = AGENTS[name]()
    frag = inst.card()
    return {
        "name": frag["name"],
        "description": frag["description"],
        "version": frag.get("version", "0.0.1"),
        "protocolVersion": "1.0",
        "supportedInterfaces": [
            {
                "url": f"{base_url.rstrip('/')}/a2a",
                "protocolBinding": "JSONRPC",
                "protocolVersion": "1.0",
            }
        ],
        "capabilities": frag.get("capabilities", {"streaming": False, "pushNotifications": False}),
        "defaultInputModes": frag.get("defaultInputModes", ["application/json"]),
        "defaultOutputModes": frag.get("defaultOutputModes", ["application/json"]),
        "skills": frag.get("skills", []),
        # OpenAPI-style security: none for Phase 0 local serving.
        "security": [],
        "securitySchemes": {},
    }


def build_all_cards(base_url: str = "http://127.0.0.1:7000") -> dict[str, dict]:
    return {name: build_agent_card(name, base_url=base_url) for name in AGENTS}


ALL_AGENT_NAMES = sorted(AGENTS)
