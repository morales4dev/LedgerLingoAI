# Proposal

## Why

The interpreter can ignore an unresolved company name and try an unrelated ledger code, risking an answer for the wrong entity. The MVP has code-valued dimensions but no name-to-code mapping, so unresolved requests must lead to clarification rather than guessing.

## What Changes

- Add deterministic safeguards around explicit company, cost center, profit center, and tax code resolution, including failed lookups and evidence for returned filter values.
- Preserve case-insensitive exact matching and the existing unique partial-code match behavior, explicitly documenting its risks.
- Carry verified resolution evidence with the structured query through reporting, and show final parameters and relevant resolution details alongside the result.
- Clarify model instructions for explicit company scope, unresolved codes, and repeated discovery calls.
- Document the MVP assumption that fiscal periods 1 through 12 correspond to January through December.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `financial-query-processing`: enforce controlled code-member resolution, report final parameters and verified resolution details, and document the fiscal-period assumption.

## Impact

- Query interpretation, structured-query metadata, discovery tool results, reporting, focused offline tests, and directly related documentation.
- The caller-facing text will include query parameters. No ledger data-model or dependency changes are anticipated.

## Non-goals

- Add a company or dimension master, names, descriptions, or name-to-code mappings.
- Change date lookup, date parsing, reporting-period support, or fiscal-calendar behavior.
- Add conversational history or modify unrelated dimensions.
