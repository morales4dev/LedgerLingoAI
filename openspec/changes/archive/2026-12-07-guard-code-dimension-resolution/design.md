# Design

## Context

The application owns the model/tool loop in `backend/src/ledgerlingo/agent.py`. The discovery lookup searches distinct ledger values and returns a status, member, and candidates. The current model may ignore a missing lookup, and the typed query validates the shape of filters rather than their provenance. A separate company-scope tool supports the existing omitted-company rule.

## Goals / Non-Goals

**Goals:**

- Prevent a missing or ambiguous explicit code lookup from being followed by selection of an unrelated code.
- Require discovery evidence for explicit code filters without treating company-scope candidates as evidence of a named company.
- Preserve verified resolution details with the final query and show them alongside the result and final parameters.
- Preserve the existing one-shot contract, omitted-company behavior, and unique partial-code matching.

**Non-Goals:**

- Change the data model, add a mapping, or normalize dates.
- Claim that deterministic checks can fully understand every natural-language expression of company scope.

## Decisions

1. **Handle explicit lookup failures in interpretation orchestration.** For the four code dimensions, stop on a missing or ambiguous lookup of a caller-supplied term and produce a typed clarification without another model turn. Do not treat an omitted-company scope lookup as an explicit member lookup: it may have been called prematurely, as in the trace. Keep the general-purpose loop and unrelated discovery behavior intact. Prompt-only handling is insufficient.

2. **Track and carry evidence per invocation.** Retain the dimension, literal caller-supplied lookup term, result status, resolved value, and exact or partial match type. Require every explicit code filter in a final query to match a successful lookup for that dimension and term; reject or clarify filters lacking evidence. A lookup term must be grounded in the question, not a code invented from scope candidates. Preserve a separate path for a sole-company default when scope is omitted; never use its candidates to resolve an explicit company name. Attach typed, verified evidence for final filters to the structured query, including the sole-company default where applicable, and ensure the trace reports a completed clarification, not a processing failure.

3. **Keep partial matching.** Prefer a case-insensitive exact match; otherwise accept one case-insensitive partial match, and clarify for zero or multiple matches. Count matches correctly even when results are bounded. Treat user input literally rather than as database wildcard syntax. This maintains the requested behavior, although a unique partial match does not prove the user intended that code. Exact-only matching would be safer but is not the selected policy.

4. **Clarify the prompt.** Tell the model to resolve the actual explicit term, not use omitted-company scope for explicit companies, not guess codes or repeat identical lookups, and request a code when unavailable. The prompt complements the deterministic checks and is not their substitute.

5. **Document the calendar assumption only.** State January fiscal-year start and period 1 = January through period 12 = December in operator-facing MVP documentation. Do not imply that individual-date normalization or month-period interpretation has been implemented.

6. **Report from the validated query and its evidence.** Carry the structured query through the calculation and reporting boundary without requiring the calculator to reinterpret evidence. Render the result together with the actual metrics, normalized period, filters and grouping, and explain applicable partial matches and the sole-company default. Validate evidence against final filter values; never generate explanations from model guesses or reconstruct resolution history after the fact. Preserve the single English text response and do not claim user confirmation.

## Risks / Trade-offs

- **A partial code matches the wrong intended member** -> Document the risk and prefer complete codes in examples.
- **Natural-language scope is classified incorrectly by the model** -> Validate grounded explicit lookups and their results, test adversarial model responses, and state that detection of omitted versus explicit company cannot be guaranteed solely by prompting. Do not silently use a scope candidate to repair a failed explicit lookup.
- **A missing or ambiguous exploratory search stops a request early** -> Only apply the stop to terms grounded in the caller's question for the four code dimensions; date and other dimension searches are unaffected.
- **New evidence checks reject outputs previously accepted without lookup** -> Update focused tests and explain the requirement in the operator documentation; preserve valid lookups and the existing sole-company default.
- **Reported assumptions differ from the actual query** -> Build the response from the validated query and verified resolution evidence, and test that contradictory evidence cannot reach calculation or reporting.

## Migration Plan

No schema or data migration is needed. Deploy the application and documentation together; rolling back the application restores the previous behavior.
