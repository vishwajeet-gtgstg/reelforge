---
id: providers-llm
kind: provider
status: done
phase: 3
depends_on: []
config_keys: [REELFORGE__PROVIDERS__LLM, REELFORGE__PROVIDERS__LLM__BASE_URL, REELFORGE__PROVIDERS__LLM__API_KEY, REELFORGE__PROVIDERS__LLM__MODEL]
contract: {input: str, output: str|dict}
acceptance_tests: [tests/unit/test_llm_real.py]
---

# Provider: LLM (openai-compat)

## Purpose
One OpenAI-compatible client, many backends — swap `base_url` + `api_key` + `model`:
local **Ollama** (free, default), or free hosted tiers (**Groq**, **OpenRouter**), or
OpenAI/Mistral/DeepSeek. Used for hook polish (`clip_discovery`) and title + hashtags
copywriting (`publish/copywriting.py`).

## License
The provider code is MIT. Model licenses are backend-specific (Ollama models vary; Groq
serves open models). Allowed by the registry.

## Config
```toml
[providers]
llm = "openai_compat"
[providers.llm_openai_compat]
model = "qwen2.5:7b"        # Ollama default; `ollama pull qwen2.5:7b`
embed_model = "nomic-embed-text"
```
Env overrides (secrets stay out of TOML):
```
REELFORGE__PROVIDERS__LLM__BASE_URL=https://api.groq.com/openai/v1
REELFORGE__PROVIDERS__LLM__API_KEY=gsk_...
REELFORGE__PROVIDERS__LLM__MODEL=llama-3.1-8b-instant
```

## Graceful degradation (critical)
`max_retries=0` so an unreachable LLM fails fast. **Every caller wraps the call in
try/except and falls back to heuristic copy** — the pipeline produces a reel with or
without an LLM. Tests assert both the real path (skip if no backend) and the fallback.

## Edge Cases
1. No LLM running -> ECONNREFUSED is immediate; fallback copy used (no hang).
2. Bad JSON -> `complete_json` raises NonRetriableError; `generate_copy` catches -> None -> fallback.
3. Auth error (401/403) -> NonRetriableError (not retried); logged.
4. Cost runaway -> per-call timeout (`timeout=60`); LiteLLM Router `max_budget` is Phase 7.

## Swap path
vLLM on a GPU server, or LiteLLM Router (multi-model fallback) — same `LLMProvider` Protocol.

## Build / Acceptance
`src/reelforge/providers/llm_openai_compat.py`. Tests in `tests/unit/test_llm_real.py`.
