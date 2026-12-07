# Proposal

## Why

In the recorded run, the interpreter sent “gross profit” to the dimension-member lookup as `dimension_id: "metrics"`, which is not an approved dimension and caused the run to fail. The tool guidance should clearly distinguish catalog metric discovery from looking up members of approved dimensions, and invalid identifiers must not reach the data lookup.

## What Changes

- Clarify that financial metrics and base concepts are discovered through the analytics catalog, and that structured queries must use exact returned metric IDs.
- Clarify that dimension-member resolution is only for actual approved dimension IDs and their explicitly requested member values; it must not be used for metric names or catalog categories.
- Safely reject invalid dimension lookup requests before they cause a tool execution failure.
- Preserve and test the existing validation that only known metric IDs are accepted in structured queries.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `financial-query-processing`: Require distinct catalog-vs-dimension tool use and prevent invalid dimension IDs or unknown metric IDs from producing executable queries.

## Impact

- Affects query interpretation guidance and discovery-tool argument validation in `backend/src/ledgerlingo/agent.py` and `backend/src/ledgerlingo/discovery_tools.py`.
- Adds or updates offline unit tests under `backend/tests/unit/`.
- No dependency or public API changes.

## Non-goals

- Changing metric definitions, aliases, or calculations.
- Changing company resolution, period normalization, or supported query dimensions.
- Adding financial metrics or dimensions to the catalog.
