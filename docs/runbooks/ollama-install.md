# Runbook: Local LLM via Ollama (Phase 3)

For the `llm` capability on the laptop (no GPU box needed).

```bash
# 1) Install Ollama (macOS)
brew install ollama        # or: curl -fsSL https://ollama.com/install.sh | sh
ollama serve &             # API on http://127.0.0.1:11434

# 2) Pull a small, open, multilingual model (Hinglish-friendly)
ollama pull qwen3:8b       # or deepseek-r1:7b, mistral:7b

# 3) Add the provider (Phase 3): implement LLMProvider(name="ollama-qwen3") and set
#    [providers] llm = "ollama-qwen3"  in config/local.toml
```

Guardrails: the registry's `big_slots` prevents the LLM overlapping Whisper/matting on
the 16GB M3. For heavy models (Llama 3.3 70B, Qwen3-72B) use a GPU server with vLLM and
point `REELFORGE__PROVIDERS__LLM__BASE_URL` at it via LiteLLM Router.
