# Tasks

## 1. Agent Trace Contract

- [x] 1.1 Add offline unit tests for ordered model-turn, assistant-response, tool-call/result, final-outcome, and failure events; cover reasoning-summary-present/unavailable responses, stable prompt/model/tool-schema fingerprints, per-turn/per-tool counters, token totals, and missing usage, and verify these tests fail before implementation.
- [x] 1.2 Implement the typed trace event/sink contract and instrument `run_agent` and the client boundary to emit fingerprints, explicit turn/tool counters, per-call and per-run token usage, and unavailable markers; verify the new agent trace tests pass and calls without a sink retain existing behavior.

## 2. CLI and Pipeline Integration

- [x] 2.1 Add CLI tests for opt-in `--trace` on normal and `interpret` commands, unchanged stdout, trace output on stderr, trace-file creation, and refusing to overwrite an existing file; verify the tests fail before implementation.
- [x] 2.2 Wire trace sink creation and cleanup into both CLI paths, propagate it through the orchestrator, and add lightweight downstream stage/outcome events; verify the CLI and orchestrator unit tests pass with tracing both enabled and disabled.

## 3. Documentation and Integration Verification

- [x] 3.1 Document trace flags, output destinations, fingerprints, counters, sensitive trace contents, and the limits of provider-supplied reasoning summaries in `backend/README.md`; verify each documented invocation matches CLI help and parsing.
- [x] 3.2 Run the complete offline backend unit suite from `backend/` and `openspec validate agent-loop-observability --type change`; verify both pass before considering the change ready for review.
