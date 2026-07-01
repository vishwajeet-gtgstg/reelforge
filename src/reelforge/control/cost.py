"""Per-Job cost ledger for the generation pipeline (hosted APIs cost real money).

Every hosted provider debits after a successful materialize. If a debit would breach the
per-Job ceiling, ``CostCeilingExceeded`` (a PolicyError) is raised so the orchestrator
REJECTS + stops the Job — no further spend. Generate dry-run never debits ($0).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from reelforge.core.errors import PolicyError


class CostCeilingExceeded(PolicyError):
    """Raised when a generate Job would exceed its cost ceiling."""


@dataclass
class CostRow:
    step: str
    provider: str
    cost_usd: float
    detail: str = ""


@dataclass
class CostLedger:
    ceiling: float
    total: float = 0.0
    rows: list[CostRow] = field(default_factory=list)

    def debit(self, *, step: str, provider: str, cost_usd: float, detail: str = "") -> None:
        if cost_usd <= 0:
            return
        if self.total + cost_usd > self.ceiling + 1e-9:
            raise CostCeilingExceeded(
                f"cost ceiling ${self.ceiling:.2f} breached at ${self.total + cost_usd:.2f} "
                f"({provider}/{step}); stopping Job to prevent further spend"
            )
        self.total += cost_usd
        self.rows.append(CostRow(step=step, provider=provider, cost_usd=cost_usd, detail=detail))

    def to_accrued(self):
        """Fold into the Job's CostAccrued for persistence/display."""
        from reelforge.control.job import CostAccrued

        return CostAccrued(usd_estimate=round(self.total, 4), tokens=0, model_calls=len(self.rows))
