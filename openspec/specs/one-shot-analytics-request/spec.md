# one-shot-analytics-request Specification

## Purpose

Defines the MVP boundary for processing an analytical question as one independent English-text request that yields a single English-text result.

## Requirements

### Requirement: Return one English text result per request

Each MVP invocation SHALL accept one English text question and return exactly one English text response to its caller. If the question cannot be answered safely, the response SHALL identify the clarification or failure outcome without awaiting more input in that invocation.

#### Scenario: Supported question

- **WHEN** a caller submits one supported English text question
- **THEN** the system returns one English text response based on the governed result

#### Scenario: Question needs clarification

- **WHEN** a caller submits a question whose ambiguity prevents a safe answer
- **THEN** the system returns one English text response identifying the clarification needed and does not await another input in the same invocation

#### Scenario: Question is unsupported or processing fails

- **WHEN** a caller submits an unsupported question or processing cannot safely complete
- **THEN** the system returns one English text response describing the unsupported or failed outcome without presenting an unvalidated answer

### Requirement: Keep request context independent

The system SHALL scope question-specific context to one invocation and SHALL NOT use a prior invocation's question or response when processing a new request.

#### Scenario: Independent requests

- **WHEN** a caller submits a second question after a prior invocation has completed
- **THEN** the second result is based on the second question and configured system data, not the prior invocation's user-specific context

### Requirement: Bound agent model turns and tool calls independently

Each agent run SHALL enforce independent limits on model requests and on the total number of tool calls across all model turns. A model turn is one model request and its response. The run SHALL NOT exceed either limit.

#### Scenario: Final response after exhausting tool calls

- **WHEN** the total tool-call budget is exhausted and a model turn remains
- **THEN** the agent can request another model response and return it if it contains a final answer without tool calls

#### Scenario: Tool batch exceeds the remaining budget

- **WHEN** a model response requests more tool calls than the remaining total budget
- **THEN** the agent rejects the batch without executing any of its calls and reports a tool-call limit failure

#### Scenario: Last model turn returns an answer

- **WHEN** the last permitted model turn returns a valid final answer
- **THEN** the agent returns that answer without making another model request

#### Scenario: Last model turn requests tools

- **WHEN** the last permitted model turn requests a valid tool batch within the remaining tool budget
- **THEN** the agent executes the batch and reports a model-turn limit failure without making another model request

#### Scenario: No tool calls allowed

- **WHEN** the total tool-call limit is zero and a model turn is available
- **THEN** the agent can return a direct final answer and rejects any requested tool calls

#### Scenario: Invalid limits

- **WHEN** the model-turn limit is less than one or the total tool-call limit is negative
- **THEN** the agent rejects the configuration before requesting the model
