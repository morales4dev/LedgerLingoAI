# financial-query-processing Specification

## Purpose

Processes one natural-language financial question through a structured query, deterministic validation and calculation, and a caller-facing report.

## Requirements

### Requirement: Represent interpreted questions as structured queries

For a supported question, the system SHALL represent the query agent's interpretation as a typed structured query for downstream validation and calculation, rather than exposing that internal structure as the caller's response.

#### Scenario: Supported question is interpreted
- **WHEN** a caller submits a supported financial question
- **THEN** the query interpretation stage produces a structured query for the orchestrator

### Requirement: Return clarification for ambiguous questions

The query interpretation stage SHALL return a typed clarification outcome when a question cannot be represented safely as a structured query.

#### Scenario: Question needs clarification
- **WHEN** a caller submits an ambiguous financial question
- **THEN** the orchestrator returns one English clarification response without invoking validation or calculation

### Requirement: Validate queries before calculation

The orchestrator SHALL validate each structured query before invoking the calculator and SHALL NOT calculate from a query whose validation result is not valid.

#### Scenario: Query passes validation
- **WHEN** the validator returns a valid result for a structured query
- **THEN** the orchestrator invokes the calculator with that query

#### Scenario: Query fails validation
- **WHEN** the validator returns a non-valid result for a structured query
- **THEN** the orchestrator does not invoke the calculator for that query

#### Scenario: Initial validator stub
- **WHEN** the initial scaffold validates a structured query
- **THEN** the validator returns a typed result indicating valid

### Requirement: Return a typed result from deterministic calculation

The calculator SHALL accept a validated structured query and return a typed financial result independently of natural-language answer generation.

#### Scenario: Initial calculator stub
- **WHEN** the initial scaffold calculates a validated structured query
- **THEN** it returns a typed financial result with an amount of 68

### Requirement: Report the calculation result to the caller

The result reporter SHALL convert the calculator's typed financial result into one English text response for the caller.

#### Scenario: Report the initial calculator result
- **WHEN** the reporter receives the initial scaffold's result with an amount of 68
- **THEN** it returns an English response that reports the amount as 68

### Requirement: Keep journal data and calculation results outside query interpretation

The query interpretation stage SHALL NOT receive journal data or calculator results. The natural-language question may be sent to the configured model during the MVP.

#### Scenario: Interpret a financial question
- **WHEN** the system sends a question for query interpretation
- **THEN** the interpretation input contains the question but not journal data or a calculator result

### Requirement: Support the complete MVP metric catalog
The query interpreter SHALL represent every supported MVP metric using its stable logical ID.

#### Scenario: Resolve a metric from the complete MVP set
- **WHEN** a caller requests `gross_profit`, `total_operating_costs`, `operating_profit`, `ebitda`, `net_finance_result`, `profit_before_tax`, `net_income`, `net_assets`, `working_capital`, `net_debt`, `gross_margin_pct`, `operating_margin_pct`, `ebitda_margin_pct`, `net_profit_margin_pct`, `current_ratio`, `quick_ratio`, `debt_to_equity`, `roa_pct`, `roe_pct`, or `untagged_pnl_check`
- **THEN** the interpreter uses the requested metric's stable logical ID in the structured query

#### Scenario: Request uses an MVP derived metric
- **WHEN** a caller asks for a configured MVP metric such as EBITDA or working capital
- **THEN** the interpreter represents that metric in a structured query for downstream processing

#### Scenario: Request uses the P&L reconciliation control
- **WHEN** a caller asks for the untagged P&L reconciliation check
- **THEN** the interpreter represents it using the `untagged_pnl_check` metric ID

#### Scenario: Request asks for a grouped time series
- **WHEN** a caller asks for a supported aggregate or metric across months, quarters, or years
- **THEN** the structured query requests grouping by those configured periods without requesting period-over-period changes

#### Scenario: Resolve a natural-language metric through the catalog
- **WHEN** a caller requests a supported metric by name, such as “gross profit”
- **THEN** the interpreter discovers it through the logical catalog and uses the exact returned metric ID in the structured query

#### Scenario: Reject an unknown metric ID
- **WHEN** the model proposes a metric ID that is not present in the supported metric catalog
- **THEN** the interpreter does not return an executable structured query containing that ID

### Requirement: Restrict query dimensions to approved physical-model dimension roles
The interpreter SHALL expose only physical-model fields marked `dimension` or `time_dimension` as query dimensions. It SHALL NOT promote other physical attributes into dimensions.

#### Scenario: Caller requests an approved dimension
- **WHEN** a caller asks to filter or group by company code, cost center, profit center, tax code, fiscal year, fiscal period, posting date, or document date
- **THEN** the interpreter uses that approved dimension in the structured query

#### Scenario: Caller requests an attribute not approved as a dimension
- **WHEN** a caller asks to group by country or currency
- **THEN** the interpreter does not represent that attribute as an approved dimension

### Requirement: Resolve dimension members through controlled discovery
The interpreter SHALL resolve requested dimension members through a read-only lookup restricted to approved dimension identifiers and SHALL use returned values rather than inventing physical identifiers or SQL.

#### Scenario: A dimension member matches uniquely
- **WHEN** a caller uses a business term that matches one member of an approved dimension
- **THEN** the structured query uses the exact member value returned by the lookup

#### Scenario: A dimension member is ambiguous or unavailable
- **WHEN** a caller's term matches multiple members or no member of an approved dimension
- **THEN** the interpreter returns a clarification outcome rather than guessing a value

#### Scenario: A financial metric is not resolved as a dimension member
- **WHEN** a caller requests a financial metric such as “gross profit”
- **THEN** the interpreter uses logical catalog discovery for the metric and does not send the metric name or catalog category to dimension-member resolution

#### Scenario: An unapproved dimension identifier is requested
- **WHEN** the model requests a dimension-member lookup using an identifier outside the approved dimensions
- **THEN** the interpreter does not execute the lookup and returns a safe clarification outcome

### Requirement: Resolve reporting periods using configured calendar rules
The interpreter SHALL normalize calendar quarters and fiscal years using versioned, configurable calendar rules and SHALL resolve “last quarter” as the most recently completed calendar quarter.

#### Scenario: Resolve an initial calendar quarter
- **WHEN** a caller requests Q1, Q2, Q3, or Q4 under the initial calendar configuration
- **THEN** the period resolves to Jan-Mar, Apr-Jun, Jul-Sep, or Oct-Dec respectively

#### Scenario: Resolve an initial fiscal year
- **WHEN** a caller requests a fiscal year under the initial calendar configuration
- **THEN** the period resolves from Jan 1 through Dec 31 of that year

#### Scenario: Resolve last quarter
- **WHEN** a caller asks for “last quarter”
- **THEN** the period resolves to the most recently completed calendar quarter relative to the request's reference date

#### Scenario: Use a configured default reporting period
- **WHEN** a caller omits the reporting period and a default is configured
- **THEN** the structured query uses that default period and its normalized date range

#### Scenario: Clarify when no reporting period default exists
- **WHEN** a caller omits the reporting period and no default is configured
- **THEN** the interpreter returns a clarification instead of guessing a period

### Requirement: Preserve metric-specific time behavior
The system SHALL apply normalized reporting periods according to each configured metric's time behavior. Flow metrics SHALL aggregate activity within the start-inclusive, end-exclusive date window. Point-in-time metrics SHALL use the balance at the end-exclusive cutoff and SHALL NOT sum activity across that window.

#### Scenario: Calculate a flow metric for a reporting period
- **WHEN** a caller requests EBITDA for a fiscal year
- **THEN** the structured query uses the configured flow metric over that year's start-inclusive, end-exclusive date window

#### Scenario: Calculate a point-in-time metric at period end
- **WHEN** a caller requests working capital at the end of a fiscal year
- **THEN** the structured query uses the point-in-time balance at that fiscal year's end-exclusive cutoff rather than summing changes during the year

### Requirement: Resolve omitted company scope safely
The interpreter SHALL use an explicitly requested company when it resolves uniquely. If company scope is omitted, it SHALL use the sole company available in the ledger only when exactly one exists; otherwise it SHALL return a clarification.

#### Scenario: Omitted company with a single ledger company
- **WHEN** a caller omits company scope and the ledger contains exactly one company
- **THEN** the structured query uses that company's approved logical dimension value

#### Scenario: Omitted company with multiple ledger companies
- **WHEN** a caller omits company scope and the ledger contains more than one company
- **THEN** the interpreter asks which company to use and does not return an executable query

### Requirement: Keep interpretation independent of physical query syntax
The interpreter SHALL produce a structured query using approved logical catalog identifiers and SHALL NOT generate SQL or expose physical table and column references in its output.

#### Scenario: Produce a structured query
- **WHEN** a caller asks a supported analytical question
- **THEN** the interpreter returns a structured query containing logical metric, dimension, filter, and period selections without SQL

### Requirement: Inspect interpretation output without downstream execution
The developer CLI SHALL provide an interpretation-only command that prints the typed query, clarification, or unsupported outcome as JSON without invoking validation, calculation, or reporting. The normal caller command SHALL retain its one-question/one-English-response behavior.

#### Scenario: Inspect a natural-language question
- **WHEN** a developer runs `ledgerlingo interpret` with one natural-language question
- **THEN** the CLI prints the typed interpretation outcome as JSON and does not invoke downstream stages

### Requirement: Reject deferred analytics families safely
The system SHALL NOT represent requests requiring ranking, driver analysis, receivables aging, customer/vendor financial breakdowns, or period-over-period comparisons as executable structured queries.

#### Scenario: Caller requests deferred analysis
- **WHEN** a caller asks for ranking, driver analysis, aging, customer/vendor financial breakdowns, or a period-over-period comparison
- **THEN** the system returns one English unsupported-outcome response without invoking validation or calculation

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
