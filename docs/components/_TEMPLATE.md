---
id: <kebab-id>            # matches agent name / provider key / subsystem
kind: agent | provider | subsystem
status: done | in-progress | todo
phase: 0 | 1 | 2 | ...
depends_on: [<ids>]
config_keys: [REELFORGE__...]
contract:
  input: docs/contracts/<in>.schema.json
  output: docs/contracts/<out>.schema.json
acceptance_tests: [tests/...::test_x]
---

# <Name>

## Purpose
One paragraph: what this does and why.

## Contract
- **Input:** <typed model / Parts> — fields that matter.
- **Output:** <typed model / Artifacts> — fields that matter.
- **Media policy:** any media is `FilePart{uri}` (asset:// or signed https), never inline.

## Dependencies
Providers / other agents / external APIs it calls.

## Config
TOML keys + env vars.

## Edge Cases
Numbered list; cross-reference docs/architecture.md §5. Each: risk → mitigation.

## Build Steps
Literal `uv`/shell commands to implement + verify.

## Acceptance Tests
The test(s) that prove it works.

## Changelog
- phase 0: stub/dryrun impl
