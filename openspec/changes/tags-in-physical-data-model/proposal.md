# Proposal

## Why

The current physical model classifies general-ledger accounts mainly by broad `account_type`, which is too coarse for consistently defining financial concepts such as depreciation, receivables, and liability subtypes. This change adds a governed account-tag schema and enforces category-scoped exclusivity so later semantic definitions can safely select accounts by stable tags.

## What Changes

- Integrate the definitions from `backend/src/resources/tags-ddl-addition.sql` into the canonical PostgreSQL schema DDL at `datasets/postgres-mvp-kit/sql/03_tables_stg_core.sql`.
- Create the `core.tag` tag catalog and `core.gl_account_tag` account-to-tag mapping with the existing primary key, foreign keys, referential behavior, and lookup index.
- Enforce that an account may have multiple tags across categories but no more than one tag within the same `tag_category`.
- Apply the DDL to the existing PostgreSQL database through the schema-application workflow and verify the tables, constraints, and index are present and safely re-applicable.
- Do not insert tag definitions or account-to-tag assignments; those DML statements will be handled in a separate change.

## Capabilities

### New Capabilities

- `account-tagging`: Stores semantic tags and account assignments while enforcing category-scoped uniqueness.

### Modified Capabilities

None.

## Impact

- Physical schema DDL: `datasets/postgres-mvp-kit/sql/03_tables_stg_core.sql`, based on `backend/src/resources/tags-ddl-addition.sql`.
- PostgreSQL schema application: `datasets/postgres-mvp-kit/scripts/04_apply_schema.sh` and the existing local database.
- A new `account-tagging` capability spec will define the tag assignment and uniqueness contract.

## Non-goals

- Inserting tag catalog rows or assigning tags to accounts; all DML is deferred to a separate change.
- Changing the existing account records, journal data, financial metrics, semantic catalog, or query-processing behavior.
- Automatically deriving or populating tags from account names or account types.
