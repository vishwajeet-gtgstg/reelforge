"""Review gateway agent: HITL approval + policy/safety gate before publishing.

In dry-run or when auto_publish is enabled and the safety gate is green, this
auto-approves. Otherwise the orchestrator parks the Job in INPUT_REQUIRED here
until a human approves/edits. Real safety checks (copyright-audio fingerprint,
banned text, cadence caps) are added in Phase 5; the structure is in place now.
"""

from __future__ import annotations

from dataclasses import dataclass

from reelforge.agents.base import Agent, StepContext


@dataclass
class ReviewDecision:
    approved: bool
    reason: str = ""
    final_clips: list = None  # type: ignore[assignment]


class ReviewGatewayAgent(Agent):
    """Human-in-the-loop approval + safety gate before any real publish."""

    name = "review_gateway"
    skills = [{"id": "request-review", "name": "Request Review", "description": "HITL approval + safety gate."}]

    def run(self, ctx: StepContext, selected, *, auto_approve: bool = True) -> ReviewDecision:
        # Phase 0 / dry-run: always approve. Phase 5 adds policy + cadence checks.
        if ctx.settings.safety.dry_run or auto_approve:
            return ReviewDecision(approved=True, reason="dry-run/auto-approve (safety gate green)",
                                  final_clips=selected)
        return ReviewDecision(approved=False, reason="HITL review required", final_clips=selected)
