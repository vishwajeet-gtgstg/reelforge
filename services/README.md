# services/

Runnable processes. In Phase 0 the CLI (`reelforge ...`) is the primary entry;
these are thin launchers for when you want each plane as its own process.

| Service | What it runs | How |
|---|---|---|
| `fileserver_svc/` | Static server over `data/fileserver_public` (so IG/dry-run payloads are fetchable). **Real now.** | `uv run python services/fileserver_svc/main.py` |
| `orchestrator_svc/` | The orchestrator as an A2A process | `uv run reelforge serve orchestrator --port 7000` |
| `agent_svcs/` | One A2A process per agent (Phase 1+) | `uv run reelforge serve <agent> --port <p>` |
| `worker_svc/` | Queue worker (Phase 1+: real task queue; Phase 0 runs in-process) | TBD |
