# Spec Delta

## MODIFIED Requirements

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
