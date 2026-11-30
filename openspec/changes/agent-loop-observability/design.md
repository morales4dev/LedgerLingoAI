# Design

## Context

See proposal.md - Why. The agent loop is application-owned in `ledgerlingo.agent.run_agent`: it constructs chat messages, calls LiteLLM, validates tool calls, executes tools, appends observations, and returns final text. `interpret` currently prints only the typed outcome; `--debug` prints exception tracebacks. The normal orchestrator adds validation, calculation, and reporting after interpretation.

The loop is bounded to five tool calls, uses async provider calls and Agents SDK function tools, and must continue to support the configured LiteLLM provider/model. Default stdout and the one-question/one-response contract must not change.

## Goals / Non-Goals

**Goals:**

- Make each agent run auditable from the initial model turn through the final interpretation or failure.
- Include the actual model-visible conversation, tool call names and arguments, tool results, timing, turn/call metadata, and provider-supplied reasoning summaries when available.
- Identify which prompt/tool/model configuration produced a run, and expose explicit per-turn, per-tool, and token counters for comparing runs.
- Keep detailed events focused on the agent loop; add only concise stage/outcome markers for the downstream normal pipeline.
- Preserve stdout compatibility and keep trace data out of output unless a developer opts in.

**Non-Goals:**

- Recovering or displaying hidden model reasoning that the provider does not return.
- Changing prompts, model providers, APIs, or analytical behavior to elicit more reasoning.
- Adding a tracing dependency, remote telemetry service, or persistent trace store.
- Expanding detailed instrumentation into validation, calculation, or reporting.

## Decisions

### Emit typed trace events from the existing loop

Add a small trace-event model and an optional event sink to the existing agent loop. Emit events at request start/completion, assistant response, tool dispatch/result, final outcome, and failure. Events should carry elapsed time and available provider usage metadata. Capture the messages and tool schemas actually sent, plus the assistant response content and tool arguments/results observed by the application.

Attach stable fingerprints for the system prompt/instruction template, tool schemas, and model configuration. Compute them from canonical serialization: prompt and schema fingerprints identify the exact definitions used, while the model fingerprint identifies the provider, exact model ID, and effective non-secret request parameters. Never include API credentials in the fingerprint input. Include the readable provider/model identity as well as the fingerprint so traces can be understood without external lookup.

Define counters consistently: a model turn is one provider completion request; tool calls are counted by the name returned by the model, with invalid or failed calls still visible in the trace; token usage is recorded per model response and summed for the run when the provider supplies it. Represent absent usage as unavailable, not zero. Include per-turn and per-run elapsed time and totals so an operator can see both repeated work and its cost.

Keep the sink optional and disabled by default. This avoids changing the loop's return contract or coupling agent execution to console output, while allowing unit tests to collect events without a live provider.

**Alternative considered:** print directly from the loop. Rejected because it mixes execution with presentation and makes trace assertions and future destinations harder.

### Surface provider-reported reasoning only

Normalize any reasoning summary already present in the configured provider response through the client boundary. If the response contains no supported summary, emit an explicit “unavailable” marker. Do not infer a rationale from tool arguments, claim to show hidden reasoning, or switch the provider/API to obtain a summary.

**Alternative considered:** move OpenAI-configured calls to the Responses API to request summaries. Rejected for this change because it would narrow or alter the existing provider-agnostic Chat Completions path. If summaries are essential for a configured model, provider/API support can be assessed separately.

### Make trace output opt-in and separate from normal output

Add the same `--trace` option to the normal CLI and `ledgerlingo interpret`. Render events as a readable, ordered trace on stderr so the normal answer or interpretation JSON remains on stdout. An optional `--trace-file PATH` writes the trace to a newly created file only; refuse to overwrite an existing path. Keep `--debug` separate for exception tracebacks.

The CLI owns sink creation and cleanup; the agent and orchestrator only emit events. The normal pipeline may add concise interpretation, validation, calculation, and reporting outcome markers, but the interpreter's model/tool turns remain the primary trace.

**Alternative considered:** write all diagnostics to stdout. Rejected because it would break scripts that consume the existing answer or JSON output.

### Treat trace contents as sensitive

Trace only on explicit request. Do not include provider credentials or unrelated environment configuration. Document that model-visible messages and tool observations can contain the user's question and business data; developers must handle stderr captures and trace files accordingly. Do not imply that trace output is automatically redacted.

**Alternative considered:** silently redact tool outputs. Rejected because it could hide the values needed to diagnose a bad lookup and would create a false privacy guarantee.

## Risks / Trade-offs

- **Trace may include sensitive financial/business context** → Keep it opt-in, avoid default persistence, refuse file overwrite, and document the contents and handling risk.
- **Provider response shapes differ and may omit reasoning or usage** → Normalize only known exposed fields and explicitly mark missing data rather than failing interpretation or reporting a false zero.
- **Trace writing can fail while processing a request** → Surface the trace-output error explicitly; do not silently claim a complete trace.
- **Verbose payloads can be large** → The existing tool-call bound limits event count; keep output tied to a single invocation and avoid retaining it beyond the selected destination.

