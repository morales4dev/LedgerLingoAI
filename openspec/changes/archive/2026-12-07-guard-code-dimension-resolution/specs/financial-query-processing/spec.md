# Spec Delta

## ADDED Requirements

### Requirement: Guard explicit code dimension resolution
The interpreter SHALL require evidence from controlled lookup before accepting explicit company, cost center, profit center, or tax code filters. A missing or ambiguous explicit code lookup SHALL produce a clarification without substituting a different code.

#### Scenario: An unresolved named company
- **WHEN** an explicit company term such as ACME has no matching company code
- **THEN** the interpreter asks for the company code and does not produce a query using another code

#### Scenario: An ambiguous partial code
- **WHEN** an explicit code term matches multiple dimension members without an exact match
- **THEN** the interpreter requests clarification rather than selecting a member

#### Scenario: A unique partial code
- **WHEN** an explicit code term supplied by the caller has one matching member
- **THEN** the interpreter may use that returned member as the filter value

#### Scenario: A filter lacks lookup evidence
- **WHEN** a structured query contains a code filter that has not been resolved for that dimension from a caller-supplied term
- **THEN** the interpreter does not return the query as executable

#### Scenario: Scope lookup is not evidence for a named company
- **WHEN** an explicitly named company cannot be resolved and a company-scope lookup returned ledger codes
- **THEN** the interpreter does not treat those codes as evidence of the named company's identity

### Requirement: Preserve verified query resolution details
The structured query SHALL carry verified resolution details for final code filters through calculation to reporting, including the caller's term and match type for explicit lookups, or the sole-company default when used. Resolution details SHALL correspond to the final filter values.

#### Scenario: Preserve a partial code match
- **WHEN** the caller supplies `1000` and a unique partial lookup resolves the cost center to `CC1000`
- **THEN** the structured query retains `CC1000` as the filter and records the supplied term and partial-match resolution for reporting

#### Scenario: Preserve a sole-company default
- **WHEN** company scope is omitted and the sole ledger company is selected
- **THEN** the structured query records the selected company and that it was selected as the sole-company default

#### Scenario: Reject inconsistent resolution evidence
- **WHEN** a query's resolution details do not correspond to its final code filters
- **THEN** the system does not report those details as verified or calculate an executable result from that query

### Requirement: Report final query parameters
For a completed calculation, the caller-facing response SHALL include the result, final metric, normalized period, filters and requested grouping, and relevant verified resolution details. It SHALL NOT invent the caller's intent or resolution history.

#### Scenario: Report a partial match
- **WHEN** a calculation uses a cost center resolved from `1000` to `CC1000` by a unique partial match
- **THEN** the response identifies `CC1000` as the final cost center and explains the partial match from `1000`

#### Scenario: Report a company default
- **WHEN** a calculation uses the sole-company default
- **THEN** the response identifies the selected company and the default selection

#### Scenario: Report final period and grouping
- **WHEN** a calculation uses a normalized reporting period and a grouping
- **THEN** the response identifies the period and grouping actually used

#### Scenario: Clarification without calculation
- **WHEN** interpretation returns a clarification instead of an executable query
- **THEN** the system returns the clarification without presenting a calculation or invented final parameters

### Requirement: Document the MVP fiscal-period assumption
The MVP SHALL document the assumption that fiscal periods 1 through 12 correspond to January through December, respectively, and that the fiscal year starts in January.

#### Scenario: Reviewing fiscal-calendar assumptions
- **WHEN** an operator reviews the MVP calendar documentation
- **THEN** the correspondence between fiscal period numbers and calendar months is stated as an assumption, not as verified source-data behavior
