"""Real LLM provider via an OpenAI-compatible endpoint.

One impl, many backends — set base_url + api_key + model:
  - Ollama (local, free):     base_url=http://127.0.0.1:11434/v1  api_key=ollama  model=qwen2.5:7b
  - Groq (free hosted tier):  base_url=https://api.groq.com/openai/v1  api_key=$GROQ_KEY  model=llama-3.1-8b-instant
  - OpenRouter / OpenAI / Mistral / DeepSeek: same shape.

Default is Ollama local so it works with zero cloud config (runbooks/ollama-install.md).
Callers MUST treat failures as non-fatal and fall back to heuristic copy — the pipeline
must never hard-break because no LLM was reachable.
"""

from __future__ import annotations

import json
import os

from reelforge.core.errors import NonRetriableError, RetriableError
from reelforge.core.logging import get_logger
from reelforge.providers.base import Capability, License, LLMProvider, ProviderMeta, Tier
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.llm")

_DEFAULTS = {
    "base_url": "http://127.0.0.1:11434/v1",  # Ollama local
    "api_key": "ollama",
    "model": "qwen2.5:7b",
    "embed_model": "nomic-embed-text",
    "timeout": 60.0,
}


def _resolve_env(v):
    """Expand a leading ``$VAR`` reference to its env value (keeps secrets out of TOML)."""
    if isinstance(v, str) and v.startswith("$"):
        return os.environ.get(v[1:], v)
    return v


@provider(ProviderMeta(
    name="openai_compat", capability=Capability.LLM, license=License.MIT, tier=Tier.LOCAL,
    cost_usd_per_call_max=0.0, timeout_seconds=90, max_concurrency=2,
))
class OpenAICompatLLM:
    """OpenAI-compatible chat + embeddings (Ollama / Groq / OpenRouter / OpenAI)."""

    def __init__(self, tenant_id: str = "self") -> None:
        from reelforge.core.config import load_config

        s = load_config()
        cfg = dict(getattr(s.providers, "llm_openai_compat", None) or {})
        # Env overrides (secrets stay out of TOML).
        cfg["base_url"] = os.environ.get("REELFORGE__PROVIDERS__LLM__BASE_URL", cfg.get("base_url", _DEFAULTS["base_url"]))
        cfg["api_key"] = os.environ.get("REELFORGE__PROVIDERS__LLM__API_KEY", cfg.get("api_key", _DEFAULTS["api_key"]))
        cfg["model"] = os.environ.get("REELFORGE__PROVIDERS__LLM__MODEL", cfg.get("model", _DEFAULTS["model"]))
        # Resolve "$ENV" references so secrets stay out of TOML (e.g. api_key = "$GROQ_KEY").
        self.base_url = _resolve_env(cfg["base_url"])
        self.api_key = _resolve_env(cfg["api_key"])
        self.model = _resolve_env(cfg["model"])
        self.embed_model = cfg.get("embed_model", _DEFAULTS["embed_model"])
        self.timeout = float(cfg.get("timeout", _DEFAULTS["timeout"]))
        self.tenant_id = tenant_id
        self._client = None

    def _client_obj(self):
        if self._client is None:
            from openai import OpenAI

            # max_retries=0 so an unreachable LLM fails fast (callers fall back gracefully).
            self._client = OpenAI(
                base_url=self.base_url, api_key=self.api_key, timeout=self.timeout, max_retries=0
            )
        return self._client

    def complete(self, system: str, user: str, *, json_schema: dict | None = None) -> str:
        client = self._client_obj()
        kwargs: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if json_schema:
            # Most OpenAI-compatible servers honor json_object mode; we also instruct in-prompt.
            kwargs["response_format"] = {"type": "json_object"}
            kwargs["messages"][1]["content"] += "\n\nReturn ONLY valid JSON."
        try:
            resp = client.chat.completions.create(**kwargs)
        except Exception as e:  # noqa: BLE001
            msg = str(e).lower()
            if any(k in msg for k in ("auth", "401", "403", "api key", "unauthorized")):
                raise NonRetriableError(f"LLM auth error: {e}") from e
            raise RetriableError(f"LLM call failed: {e}") from e
        return resp.choices[0].message.content or ""

    def complete_json(self, system: str, user: str, *, json_schema: dict) -> dict:
        """Convenience: complete + parse JSON. Raises NonRetriableError on parse failure."""
        raw = self.complete(system, user, json_schema=json_schema)
        try:
            start = raw.find("{")
            end = raw.rfind("}")
            return json.loads(raw[start : end + 1]) if start >= 0 else json.loads(raw)
        except Exception as e:  # noqa: BLE001
            raise NonRetriableError(f"LLM returned non-JSON: {raw[:120]!r}") from e

    def embed(self, texts: list[str]) -> list[list[float]]:
        client = self._client_obj()
        try:
            resp = client.embeddings.create(model=self.embed_model, input=texts)
            return [d.embedding for d in resp.data]
        except Exception as e:  # noqa: BLE001
            raise RetriableError(f"LLM embed failed: {e}") from e
