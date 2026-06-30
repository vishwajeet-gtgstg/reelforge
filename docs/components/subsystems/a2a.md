# Subsystem: A2A Transport

**Files:** `src/reelforge/a2a/` (`cards.py`, `server.py`)

Real **Agent2Agent (A2A)** — Google's open inter-agent protocol, spec v1.0.

- **Agent Card** at `/.well-known/agent-card.json`: `supportedInterfaces[]`
  (JSONRPC/GRPC/HTTP+JSON), `capabilities`, `skills[]`. Built dependency-free in
  `cards.py` (always works, even without the SDK).
- **JSON-RPC methods:** `SendMessage`, `SendStreamingMessage`, `GetTask`, `ListTasks`,
  `CancelTask`, `SubscribeToTask`, push-notification CRUD, `GetExtendedAgentCard`.
- **Task lifecycle:** SUBMITTED/WORKING/INPUT_REQUIRED/AUTH_REQUIRED/COMPLETED/CANCELED/
  FAILED/REJECTED. Carries `history[]` (Messages) + `artifacts[]` (results).
- **Parts (no kind discriminator):** `TextPart{text}`, `DataPart{data,mediaType}`,
  `FilePart{uri|raw, filename, mediaType}`. **Media >256 KiB MUST be `FilePart{uri}`**
  (content-addressed asset) — never inline base64.
- **Streaming:** SSE; events `task / message / statusUpdate / artifactUpdate`.
- **Push notifications:** webhook model, `application/a2a+json`, at-least-once, backoff.
- **Serving:** `reelforge serve <agent> --port`. Uses `a2a-sdk` + Starlette when the
  `serve` extra is installed (`uv sync --extra serve`); else a stdlib card-only server
  (discovery always works). **Phase 0 runs agents in-process**; per-agent A2A task
  execution (streaming + push, each agent its own resumable process) lands in Phase 1.
- **A2A vs MCP:** A2A = inter-agent peer comms; MCP = agent-to-tool. They compose — an
  A2A agent may use MCP internally.
