# Tasks

## 1. Code lookup behavior

- [x] 1.1 Add focused lookup tests for exact, unique partial, ambiguous, missing, literal wildcard characters, and bounded-result edge cases; verify they exercise company, cost center, profit center, and tax code lookups.
- [x] 1.2 Implement literal case-insensitive code matching with exact-match precedence and reliable uniqueness detection; run the focused lookup tests.

## 2. Interpretation safeguards

- [x] 2.1 Add offline tests reproducing the ACME trace, missing and ambiguous code lookups for the four dimensions, ungrounded model-supplied terms, invented final filters, and successful explicit and omitted-company cases; verify they fail before implementation.
- [x] 2.2 Enforce grounded lookup evidence and deterministic clarification for explicit code failures, keeping sole-company defaults separate and traces complete; run the focused interpretation and tracing tests.
- [x] 2.3 Improve the interpretation prompt and tool descriptions to prevent scope misuse, guessing, and repeated lookups; verify focused interpretation tests and successful discovery behavior.
- [x] 2.4 Add typed query metadata for verified explicit match terms and types or sole-company defaults, validate consistency with final filters, and verify focused model and interpretation tests.

## 3. Reporting

- [x] 3.1 Add focused tests for final metrics, period, filters, grouping, partial-match explanations, company defaults, and inconsistent evidence; verify failures before implementing reporting.
- [x] 3.2 Carry the validated query and its evidence through calculation to reporting, and render the actual parameters and relevant resolution details alongside the result; run the focused orchestrator and reporting tests.

## 4. Documentation and integration

- [x] 4.1 Document final parameter reporting, unique partial-code matching and its risks, the one-shot clarification behavior, and the January-to-December fiscal-period assumption in operator documentation; verify the text does not claim new date handling.
- [x] 4.2 Run the offline backend unit suite and `openspec validate guard-code-dimension-resolution --type change`; resolve failures caused by this change.

## Workflow follow-up

- Review the change and archive only after explicit user approval.
