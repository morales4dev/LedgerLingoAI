# Tasks

## 1. Separate catalog discovery from dimension lookup

- [x] 1.1 Clarify the interpreter prompt and tool descriptions so metrics/base concepts use catalog search and dimension-member lookup only accepts approved dimension IDs and caller-supplied member terms; verify the model-facing tool guidance in focused unit tests.
- [x] 1.2 Guard unapproved dimension IDs before lookup and return a safe clarification; add a regression test proving `dimension_id: "metrics"` never invokes the lookup and verify it with the targeted query-interpretation tests.
- [x] 1.3 Clarify in the model-facing tool descriptions and prompt that catalog search finds metric and dimension definitions while member lookup resolves a specific dimension value, with examples including `company_code` and `1000`; verify the guidance with focused unit tests.

## 2. Preserve metric ID validation

- [x] 2.1 Add a regression test proving an unknown query metric ID such as `metrics` cannot produce an executable structured query; verify with the targeted model/query validation tests.
