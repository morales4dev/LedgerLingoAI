# LedgerLingoAI backend

Operator runbook for the Python agent core.

## Stack

Python 3.12-3.13. Dependencies and supported Python versions are declared in `pyproject.toml`, with exact resolutions in `uv.lock`. The local environment is `.venv`.

The importable async agent core and CLI live under `src/ledgerlingo/`. The application uses LiteLLM's async Python SDK to call the configured provider directly. Tools are defined with the OpenAI Agents SDK's `@function_tool`; an explicit Python loop dispatches them without the SDK Runner.

## Setup

The backend environment lives at `.venv` and is managed by uv. From this directory (`backend/`):

```bash
uv sync --locked
```

Copy `.env.example` to `.env` at the **repo root** (one directory above this file). Set `MODEL_NAME` to a LiteLLM provider/model identifier and set that provider's API key, such as `OPENAI_API_KEY`. For dimension discovery, also set `LEDGERLINGO_READONLY_DATABASE_URL` to a PostgreSQL connection URL whose database role has read-only access. The adapter limits its sessions to read-only transactions and only issues allowlisted, parameterized `SELECT` queries. `.env` is gitignored.

## Run

From this directory:

```bash
uv run --locked ledgerlingo "Ask one English question here"
```

The CLI is the MVP caller: one invocation submits one English question, calls the application orchestrator, and prints one English result. LiteLLM makes async model calls within that invocation without a separately managed client. The interpreter uses bounded discovery tools and returns a structured query, clarification, or unsupported outcome; the orchestrator returns clarification and unsupported messages directly, and otherwise validates the query, calls the deterministic calculator, and reports its result.

Developers can inspect the typed interpretation without running validation, calculation, or reporting:

```bash
uv run --locked ledgerlingo interpret "What was gross profit for ACME in Q1 2024?"
```

This command prints a JSON `query`, `clarification`, or `unsupported` outcome. Query JSON uses logical metric and dimension IDs and includes the normalized start-inclusive/end-exclusive period; the command does not produce a financial answer. The normal `ledgerlingo "question"` invocation remains the one-question/one-English-response path.

Company, cost center, profit center, and tax code lookups use ledger codes, not a name-to-code mapping. An exact case-insensitive code match takes precedence; otherwise, one literal partial match is accepted. A unique partial match can still be the wrong code, so supplying the complete code is safer. Missing or ambiguous explicit matches return a clarification; resubmit the full question with the code because the MVP does not retain conversation history. If company is omitted, the sole ledger company can be selected; otherwise the user must specify one.

The model still interprets natural language, so it can misidentify which dimension a term belongs to or incorrectly infer that company was omitted. Lookup checks cannot guarantee the user's intent. The normal result includes the final metric, normalized period, filters, grouping, and verified partial-match or sole-company details so users can inspect the interpretation. The MVP assumes the fiscal year begins in January and fiscal periods 1 through 12 correspond to January through December; this is an assumption, not a verification of source data. These assumptions do not add individual-date or monthly reporting-period parsing.

On handled provider or runtime failures, the normal command writes a concise diagnostic hint to stderr while keeping the user-facing response unchanged. Add `--debug` to either command to print the full exception traceback:

```bash
uv run --locked ledgerlingo --debug "Ask one English question here"
uv run --locked ledgerlingo interpret --debug "What was gross profit for ACME in Q1 2024?"
```

Tracebacks can contain provider or connection details; redact them before sharing.

### Agent trace (opt-in)

Use `--trace` to inspect the agent's ordered model turns and tool activity. The normal answer or interpretation JSON remains on stdout; the readable trace is written to stderr:

```bash
uv run --locked ledgerlingo --trace "What was gross profit for ACME in Q1 2024?"
uv run --locked ledgerlingo interpret "What was gross profit for ACME in Q1 2024?" --trace
```

To also save structured JSON Lines, pass `--trace-file PATH` together with `--trace`:

```bash
uv run --locked ledgerlingo --trace --trace-file ./traces/agent-run.jsonl "What was gross profit for ACME in Q1 2024?"
```

The trace is still written to stderr, and each JSONL record represents one event. The parent directory must already exist, and the CLI refuses to overwrite an existing trace file. Tracing is disabled unless requested.

Agent events include the actual model-visible messages and tool schemas, assistant responses, tool names/arguments/results, available provider reasoning summaries, timings, and failures. SHA-256 fingerprints identify the system prompt, tool schemas, and configured model/request configuration without replacing the readable model name. Each model request is one turn; tool calls are counted by the name returned by the model, including calls that later fail validation or execution. Per-response token usage is included when supplied, with run totals and turn/tool counters in the final agent event. Missing token usage is shown as unavailable, not zero.

Provider APIs do not expose complete hidden chain-of-thought through this trace. A reasoning summary is shown only when the configured provider response supplies one; otherwise its status is `unavailable`. The normal pipeline adds only concise interpretation, validation, calculation, reporting, and outcome markers.

Treat stderr captures and trace files as sensitive: model-visible messages and tool observations can contain the question and business data, and provider-supplied summaries or error details may also be present. Trace output is not automatically redacted. Do not share or retain it outside approved handling practices.

The current validator checks structured-query consistency, including resolution evidence, but is otherwise a stub; the calculator is a stub that always returns `68`. These results are demonstrative and are not calculated from journal entries. The interpreter can use the logical catalog, normalized calendar, and bounded read-only dimension-member lookups, but it does not retrieve journal entries or calculation results. Clarification, unsupported, and safe processing-failure outcomes are returned without waiting for another input. The validator is not exposed as an agent tool.

The lower-level agent loop can still dispatch explicit `@function_tool`-decorated functions, validates their arguments, and bounds tool iterations. Runner-managed approvals, guardrails, dynamic enablement, tool timeouts, and deferred loading are not supported.

`run_agent` accepts independent limits: `max_model_turns` defaults to 6 model requests, and `max_tool_calls` defaults to 5 calls in total across those turns. Both are keyword arguments to the lower-level API, not CLI options. After the tool-call budget is exhausted, a remaining model turn can still return a final answer; a further tool request is rejected. A valid tool batch on the final model turn is executed, but if no turn remains for a final answer, the agent raises `AgentLoopLimitError` without making another model request. Such tools can have side effects even though the run fails.

## Test

From this directory:

```bash
uv run --locked python -m pytest
```

Offline unit tests live in `tests/unit/` and mock model responses; they do not require provider credentials or network access. They cover configured provider routing, the one-shot English contract, clarification, unsupported and failure outcomes, internal tool iteration, and isolation across consecutive invocations. A live provider smoke test is optional and requires provider credentials.

An optional interpretation evaluation compares live provider outputs with the logical fields in the golden set without asserting exact wording. Enable it explicitly with configured provider credentials:

```bash
LEDGERLINGO_RUN_LIVE_INTERPRETATION_EVAL=1 uv run --locked python -m pytest tests/integration/test_live_interpretation.py
```
