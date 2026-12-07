# Tasks

## 1. Independent agent limits

- [x] 1.1 Add offline tests for independent turn and total tool-call limits, including a 2+3 tool-call run followed by an answer, and verify they fail before implementation.
- [x] 1.2 Add tests for final-turn tool execution without a subsequent model request, oversized batch rejection, zero tool calls, invalid limits, and relevant trace events; verify the new boundary cases.
- [x] 1.3 Implement and validate the separate `max_model_turns` parameter and total tool-call budget; verify the focused agent and tracing tests pass.
- [x] 1.4 Document the independent defaults and final-turn behavior in the backend runbook; verify the descriptions match the implementation.

## 2. Integration verification

- [x] 2.1 Run the offline backend unit suite and validate this OpenSpec change; verify both pass.
