## ADDED Requirements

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
