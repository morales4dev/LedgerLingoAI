# Proposal

## Why

The interpretation loop currently hides its model turns and tool dispatch, so developers can see the final structured query but not how the agent reached it. An opt-in trace will make agent behavior inspectable for debugging and tuning without changing the default CLI output.

## What Changes

- Add an opt-in `--trace` mode to both the normal CLI invocation and `ledgerlingo interpret`; keep tracing disabled by default.
- Capture the agent loop from its initial model request through its final outcome, including model-visible messages, provider-exposed reasoning summaries when available, tool names and arguments, tool results, turn boundaries, failures, and timings.
- Record stable prompt, model/configuration, and tool-schema fingerprints, plus per-turn model-request counts, per-tool call counts, and input/output token usage per call and per run when available.
- Keep detailed tracing centered on the agent loop. In the normal pipeline, include only lightweight downstream stage/outcome events.
- Preserve existing stdout behavior by writing trace output to stderr; allow explicitly saving a trace to a new file.
- Clearly mark provider reasoning summaries as unavailable when not supplied. Do not claim to expose hidden internal reasoning or log credentials.
- Document trace contents, activation, and sensitivity in the backend runbook.

## Non-goals

- Exposing a model's complete hidden chain of thought.
- Changing the configured provider, model API, agent prompts, or analytical behavior to obtain reasoning data.
- Deep tracing or performance optimization of deterministic validation, calculation, or reporting.
- Enabling trace output or persistence by default.

## Capabilities

### New Capabilities

None. This is developer-facing CLI instrumentation, not a new product behavior.

### Modified Capabilities

None. The change declares `skip_specs: true` because it is tooling-only.

## Impact

- `backend/src/ledgerlingo/agent.py`: emit agent-loop trace events while model turns and tools execute.
- `backend/src/ledgerlingo/cli.py` and `backend/src/ledgerlingo/orchestrator.py`: expose opt-in tracing while preserving normal output and the one-question/one-response contract.
- `backend/src/ledgerlingo/client.py`: make provider response metadata needed by tracing available without exposing credentials.
- `backend/tests/unit/`: verify trace events, CLI opt-in behavior, and unchanged default output.
- `backend/README.md`: document usage and warn that traces may contain prompts and business data.
