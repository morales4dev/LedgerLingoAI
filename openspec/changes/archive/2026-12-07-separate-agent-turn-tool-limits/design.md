# Design

## Context

The existing loop in `backend/src/ledgerlingo/agent.py` derives its maximum model requests from `max_tool_calls + 1`. It validates each complete tool batch before dispatch and emits optional trace events around model and tool activity. See the proposal and delta specification for the desired behavior.

## Goals / Non-Goals

**Goals:**

- Make each budget independently configurable on `run_agent`, with exact boundary behavior.
- Preserve the existing default of five total tool calls and the existing default ceiling of six model requests.

**Non-Goals:**

- Adding CLI options, per-turn call budgets, or a new answer-generation request beyond the turn limit.

## Decisions

1. Add `max_model_turns` as a positive keyword argument with default 6. Keep `max_tool_calls` non-negative with default 5. The turn count is the number of model requests, not tool calls or tool execution rounds. This maintains existing default ceilings while making custom budgets independent; previously changing `max_tool_calls` also changed the turn ceiling.
2. Bound the loop by `max_model_turns`. Check the total tool budget only after a response actually requests calls, allowing an answer after the budget is used. Retain the current whole-batch rejection if requested calls exceed the remaining budget and retain whole-batch argument validation before dispatch.
3. Execute an admissible batch on the final model turn, then raise `AgentLoopLimitError` for the turn limit rather than making an extra request. A direct answer on the final turn succeeds. Existing tool errors propagate normally, and existing tracing reports tool completion or failure and the final agent failure.
4. Continue advertising tools and using the existing tool choice when the budget is exhausted. A new tool request is rejected explicitly; no additional behavior is imposed on the model.

## Risks / Trade-offs

- Final-turn tool calls may have side effects or consume resources without producing a model-synthesized answer → document the behavior and test it explicitly.
- Callers that customize only `max_tool_calls` no longer implicitly customize the model-turn ceiling → document the independent defaults and use focused compatibility tests.

## Migration Plan

Deploy with the new default parameter; existing default callers require no configuration changes. Callers requiring more than six model turns can explicitly set the new parameter. Roll back by reverting the implementation and its documentation if needed.
