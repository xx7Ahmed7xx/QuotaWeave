# Storage and observation history

## Existing and persistent interfaces

`QuotaStorage` exposes `save`, `get`, and `list_all`. `QuotaEngine` depends on
that protocol, so the domain and core do not depend on SQLite. `InMemoryStorage`
is the lightweight reference implementation of current-status reconciliation.
`SQLiteStorage` implements the same protocol and adds `list_observations`,
`get_resolution_reason`, and `rebuild`.

## SQLite schema version 1

| Table | Purpose |
| --- | --- |
| `schema_info` | Singleton schema version record. |
| `observations` | Immutable incoming observations, keyed by stable SHA-256 content identity. |
| `resolved_statuses` | One provider/resource pointer to the winning observation and its resolution reason. |

An observation identity hashes normalized provider/resource, limit, usage, unit,
UTC-normalized observation and reset instants, source, and confidence. Thus a
resubmission with equivalent timestamp offsets is a duplicate. The first
submission's timestamp representation remains stored. Duplicate writes return
an unchanged or retained `SaveResult` as appropriate and create no new row.

## Reconciliation and consistency

Every valid unique observation is inserted into history, whether or not it
wins. Resolution uses the Phase 2A ordering: source authority first, then
timestamp, then confidence, then the stable lexical tie-break of unit, limit,
usage, and reset timestamp. Lower-authority or older equal-authority evidence
cannot replace the winner. Conflicts remain queryable in history.

Save uses `BEGIN IMMEDIATE`; the observation insert and resolved pointer update
commit or roll back together. Observations have database triggers preventing
updates and deletes. Rebuild uses a transaction to recalculate resolved
pointers from all history; observation rows are not modified.

Initialization creates version 1 in a transaction. A database claiming a
version newer than the implementation supports is rejected. Future schema
changes should add explicit version-to-version migrations before changing the
schema version.

## Lifecycle and limitations

Construct `SQLiteStorage("path/to/quotaweave.db")` or
`SQLiteStorage(":memory:")`. Close it explicitly or use it as a context
manager. SQLite connections are synchronous and scoped to the creating thread.
For inspection, `SQLiteStorage("path/to/quotaweave.db", read_only=True)` opens
an existing schema-version-1 file with SQLite URI `mode=ro`; saves and rebuilds
raise `PermissionError`, and missing or unsupported databases are not created
or migrated.
The schema stores one resolved status per normalized key. It does not yet
apply freshness-based authority changes, expose deletion/retention controls,
or retain a separate resolution-event audit log. In-memory storage still keeps
only current statuses.
