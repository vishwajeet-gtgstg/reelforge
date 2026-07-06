"""G5 async resumption: park a generate step on a hosted-API webhook, then resume it.

Generation steps that call hosted models (avatar/video-gen; G2/G3) take tens of seconds to
minutes. With webhooks a step can submit, persist an ExternalRequest, park the job in
``PENDING_EXTERNAL``, and return. When the provider POSTs back (or the sweeper fires), we
poll for trusted terminal state, materialize the asset, and re-enter ``process(job)`` at the
parked step (the step re-polls instead of re-submitting -> no double-spend).

Key-free: the receiver + facilitator + sweeper are real and unit-tested with an in-process
fake verifier. Real fal ED25519 verification and Replicate re-poll land alongside the G2/G3
real-HTTP adapters (when you add API keys); until then the skeleton adapters raise
NonRetriableError so an UNSIGNED callback can't be silently trusted.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from reelforge.control.job import ExternalRequest, Job, JobState
from reelforge.core.logging import get_logger

log = get_logger("reelforge.webhooks")

# How long a parked job may wait for its webhook before the sweeper re-arms it.
SWEEP_AFTER_MINUTES = 10


def _generate_state_for(step: str) -> str:
    return {
        "trend_research": "researching", "script": "scripting", "voiceover": "voiceover",
        "avatar": "avatar_gen", "broll": "broll_gen", "generate_compose": "gen_composing",
        "review": "awaiting_review", "thumbnail": "thumbnailing", "publish": "publishing",
    }.get(step, "submitted")


class WebhookFacilitator:
    """Park a hosted step and resume it by request_id. Bound to an Orchestrator."""

    def __init__(self, orchestrator) -> None:  # noqa: ANN001  (avoid import cycle)
        self.orch = orchestrator

    def park(self, job: Job, *, step: str, provider: str, request_id: str,
             chunk_index: int = 0, webhook_url: str = "") -> Job:
        """Record a submitted hosted call so a later webhook/sweeper can resume by id."""
        job.external_requests.append(ExternalRequest(
            step=step, provider=provider, request_id=request_id, chunk_index=chunk_index,
            status="submitted", submitted_at=datetime.now(timezone.utc),
        ))
        job.state = JobState.PENDING_EXTERNAL
        job.step_cursor.current_step = step  # resume point
        self.orch.job_store.upsert(job)
        log.info("webhook.park", job_id=job.job_id, step=step, provider=provider,
                 request_id=request_id, has_webhook=bool(webhook_url))
        return job

    def resume(self, request_id: str, *, step: str, provider: str) -> Job:
        """Find the parked job by request_id and re-enter the orchestrator at its step.

        The provider (at the step) re-polls the in-progress ExternalRequest instead of
        re-submitting (no double-spend), then materializes and completes the step.
        """
        job = self.find_parked(request_id, step=step, provider=provider)
        if job is None:
            raise KeyError(f"No parked job for request_id={request_id}")
        log.info("webhook.resume", job_id=job.job_id, request_id=request_id, step=step)
        job.state = JobState(_generate_state_for(step))
        self.orch.job_store.upsert(job)
        return self.orch.process(job)

    def find_parked(self, request_id: str, *, step: str, provider: str) -> Job | None:
        """Scan job rows for a PENDING_EXTERNAL job with a matching non-terminal request."""
        for j in self._parked_jobs():
            for req in j.external_requests:
                if (req.request_id == request_id and req.step == step
                        and req.provider == provider
                        and req.status not in ("succeeded", "failed", "timed_out")):
                    return j
        return None

    def _parked_jobs(self) -> list[Job]:
        """All PENDING_EXTERNAL jobs we can see (scans the self/owner tenant row list)."""
        seen: dict[str, Job] = {}
        for tenant in ("self",):
            try:
                for j in self.orch.job_store.list(tenant):
                    if j.state == JobState.PENDING_EXTERNAL:
                        seen[j.job_id] = j
            except Exception:  # noqa: BLE001  (store missing for a tenant -> skip)
                continue
        return list(seen.values())


def receive(provider: str, headers: dict[str, str], body: bytes,
            *, register: dict[str, Callable[[dict[str, str], bytes], bool]],
            facilitator: WebhookFacilitator) -> dict[str, Any]:
    """HTTP receiver entrypoint: verify -> parse request_id -> resume.

    ``register`` maps provider -> a verifier callable ``(headers, body) -> bool``. In the
    real deployment this is the adapter's ``verify_webhook`` (fal ED25519 vs JWKS; Replicate
    unsigned -> re-poll). Tests inject a fake register so no network/keys are needed.
    """
    verifier = register.get(provider)
    if verifier is None:
        return {"ok": False, "status": 404, "detail": f"unknown provider {provider}"}
    try:
        if not verifier(headers, body):
            return {"ok": False, "status": 401, "detail": "bad signature"}
    except Exception as e:  # noqa: BLE001  (signature lib missing -> reject, don't trust)
        return {"ok": False, "status": 401, "detail": f"verify failed: {e}"}

    try:
        request_id = _parse_request_id(provider, body)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "status": 400, "detail": f"no request_id: {e}"}

    step = headers.get("x-reelforge-step", "")
    if not step:
        return {"ok": False, "status": 400, "detail": "missing x-reelforge-step header"}
    try:
        facilitator.resume(request_id, step=step, provider=provider)
    except KeyError as e:
        return {"ok": False, "status": 404, "detail": str(e)}
    return {"ok": True, "status": 200, "request_id": request_id}


def sweep(facilitator: WebhookFacilitator, *, now: datetime | None = None) -> list[str]:
    """Re-arm parked jobs whose submitted webhook is overdue (no callback received).

    Returns the request_ids that are overdue. The caller (a cron/loop) re-polls each via the
    adapter to materialize + resume. Keeps generate jobs from hanging forever if a webhook
    is dropped. (Re-poll, never re-submit -> no double-spend.)
    """
    now = now or datetime.now(timezone.utc)
    armed: list[str] = []
    for j in facilitator._parked_jobs():
        for req in j.external_requests:
            if req.status != "submitted":
                continue
            if (now - req.submitted_at) >= timedelta(minutes=SWEEP_AFTER_MINUTES):
                armed.append(req.request_id)
                log.info("webhook.sweep.rearm", job_id=j.job_id,
                         request_id=req.request_id, step=req.step, provider=req.provider)
    return armed


def _parse_request_id(provider: str, body: bytes) -> str:
    try:
        payload = json.loads(body)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"undecodable body: {e}") from e
    if not isinstance(payload, dict):
        raise ValueError("body is not a JSON object")
    rid = payload.get("request_id") or payload.get("id")
    if not rid:
        raise ValueError("body has no request_id")
    return str(rid)
