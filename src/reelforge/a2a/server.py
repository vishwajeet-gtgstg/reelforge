"""Serve an agent over A2A.

If the ``serve`` extra is installed (``uv sync --extra serve`` -> a2a-sdk + starlette
+ uvicorn), we mount a real A2A JSON-RPC endpoint via A2AStarletteApplication with a
generic executor. Otherwise (or if SDK wiring hits a version mismatch) we fall back to
a stdlib HTTP server that still serves a spec-valid agent card at
/.well-known/agent-card.json, so discovery works with zero extras.

Full per-agent task execution over A2A (each agent as its own resumable process,
streaming + push notifications) is layered in from Phase 1 — see
docs/components/subsystems/a2a.md.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from reelforge.a2a.cards import build_agent_card
from reelforge.core.logging import get_logger

log = get_logger("reelforge.a2a")


def serve_agent(name: str, *, host: str = "127.0.0.1", port: int = 7000) -> None:
    base_url = f"http://{host}:{port}"
    card = build_agent_card(name, base_url=base_url)
    log.info("a2a.serve", agent=name, url=base_url)

    try:
        _serve_with_sdk(name, card, host, port)
    except ImportError:
        log.warning("a2a.sdk_missing", hint="uv sync --extra serve  (using card-only stdlib server)")
        _serve_card_only(name, card, host, port)
    except Exception as e:  # noqa: BLE001  (SDK version drift -> graceful fallback)
        log.warning("a2a.sdk_fallback", error=str(e), hint="using card-only stdlib server")
        _serve_card_only(name, card, host, port)


def _serve_with_sdk(name: str, card: dict, host: str, port: int) -> None:
    from a2a.server.agent_execution import AgentExecutor, RequestContext
    from a2a.server.events import EventQueue
    from a2a.server.request_handlers import DefaultRequestHandler
    from a2a.server.tasks import InMemoryTaskStore
    from a2a.utils import new_agent_text_message
    import uvicorn

    # SDK AgentCard constructor kwargs vary across versions; build defensively.
    from a2a.server.apps import A2AStarletteApplication
    from a2a.types import AgentCapabilities, AgentCard, AgentSkill

    skills = [AgentSkill(**s) for s in card.get("skills", [])]
    sdk_card = AgentCard(
        name=card["name"], description=card["description"], url=f"{host}:{port}",
        version=card.get("version", "0.0.1"),
        capabilities=AgentCapabilities(streaming=False, pushNotifications=False),
        skills=skills,
        defaultInputModes=card.get("defaultInputModes", ["application/json"]),
        defaultOutputModes=card.get("defaultOutputModes", ["application/json"]),
    )

    class DescribeExecutor(AgentExecutor):
        """Phase 0 executor: confirms the A2A transport by acknowledging the request.
        Phase 1 replaces this with a per-agent executor that calls agent.run()."""

        async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
            await event_queue.enqueue_event(
                new_agent_text_message(f"ReelForge A2A ack: agent='{name}' ready.")
            )

        async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:  # noqa: ARG002
            return None

    handler = DefaultRequestHandler(agent_executor=DescribeExecutor(), task_store=InMemoryTaskStore())
    application = A2AStarletteApplication(agent_card=sdk_card, http_handler=handler)
    uvicorn.run(application.build(), host=host, port=port)  # type: ignore[attr-defined]


def _serve_card_only(name: str, card: dict, host: str, port: int) -> None:
    body = json.dumps(card, indent=2).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path in ("/.well-known/agent-card.json", "/"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, fmt, *args):  # noqa: ARG002
            pass

    log.info("a2a.card_only_server", agent=name, host=host, port=port)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
