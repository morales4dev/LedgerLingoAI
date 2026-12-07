# Proposal

## Why

The agent derives its model-turn bound from its tool-call budget, so callers cannot control these independent resources separately. Reaching the tool-call budget must not prevent a final model response when model turns remain.

## What Changes

- Add an independent, strict maximum for model requests per agent run.
- Retain a separate limit for total tool calls across all model turns.
- Allow the model to answer after the tool budget is exhausted while turns remain, and execute valid tool calls on the last allowed turn before reporting that no further model request is permitted.
- Preserve existing validation, tool dispatch, failure propagation, and tracing behavior.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `one-shot-analytics-request`: Bound model turns and tool calls independently within an invocation.

## Impact

- The lower-level agent API and loop, offline unit tests, and backend operator documentation.
- No dependency or provider API changes.

## Non-goals

- Per-turn tool-call limits, CLI configuration options, and changes to the provider API or orchestration architecture.
