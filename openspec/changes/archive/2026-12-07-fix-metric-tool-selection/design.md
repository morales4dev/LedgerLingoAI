# Design

## Context

See `proposal.md` for the motivating trace and `specs/financial-query-processing/spec.md` for the behavior contract. The query interpreter already validates final structured-query metric IDs against the supported metric set. However, the dimension lookup tool accepts a free-form string, and the pre-tool guard currently does not reject identifiers outside the code-dimension subset before lookup.

## Goals / Non-Goals

**Goals:**

- Make the catalog-search and dimension-member tools unambiguous in their descriptions and in the interpretation prompt.
- Reject unsupported dimension identifiers before invoking dimension lookup, returning a safe clarification rather than an execution error.
- Preserve the existing final-query validation against supported metric IDs.

**Non-Goals:**

- Changing the catalog, metric aliases, or calculations.
- Replacing the agent orchestration or changing period/company resolution.

## Decisions

- **Use the catalog as the sole source of metric IDs.** State that metric names and base concepts are searched in the catalog and that only exact returned metric IDs belong in the query's `metrics` list. Keep dimension-member wording focused on approved dimension IDs and caller-supplied member terms. This is preferred over relying on tool names alone, which did not prevent the traced confusion.
- **Keep invalid dimension IDs guardable at runtime.** Check requested dimension IDs against the approved dimension set before invoking the lookup and return a clarification for unsupported IDs. A schema-only enum was considered, but tool argument schema validation runs before the interpretation guard; an enum rejection there would fail the run rather than produce the specified clarification.
- **Retain query-level metric validation.** `StructuredQuery` already rejects IDs outside `METRIC_IDS`. Keep that invariant and cover it with a regression test instead of adding a second metric allowlist.

## Risks / Trade-offs

- [The approved-dimension check could drift from the catalog] → Derive it from the existing approved-dimension constant and test an invalid ID such as `metrics` never reaches the lookup.
- [Prompt wording alone may not prevent every wrong tool choice] → The runtime guard remains authoritative; tool descriptions and prompt clarify correct use but are not the enforcement boundary.

## Migration Plan

No data or API migration is required. Deploy the prompt/tool-guard change with the regression tests; rollback consists of reverting the code change.
