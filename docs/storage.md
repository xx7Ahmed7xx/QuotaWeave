# Storage and observation history

## Existing and persistent interfaces

`QuotaStorage` exposes `save`, `get`, and `list_all`. `QuotaEngine` depends on
that protocol, so the domain and core do not depend on SQLite. `InMemoryStorage`
is the lightweight reference implementation of current-status reconciliation.
`SQLiteStorage` implements the same protocol and adds `list_observations`,
`get_resolution_reason`, and `rebuild`.

## SQLite schema versions 1 and 2

| Table | Purpose |
| --- | --- |
| `schema_info` | Singleton schema version record. |
| `observations` | Immutable incoming observations, keyed by stable SHA-256 content identity. |
| `resolved_statuses` | One provider/resource pointer to the winning observation and its resolution reason. |
| `evidence_records` (v2) | Immutable provider/resource evidence with explicit profile and scope metadata. |
| `measurements` (v2) | Immutable optional typed measurements belonging to an evidence record. |
| `assessments` (v2) | Mutable derived state per provider/resource/scope, with winner, reason, and caller freshness policy. |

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

New databases are initialized through version 1 and migrated to version 2 in
one transaction. The additive v1-to-v2 migration preserves every observation
ID and value and backfills one `legacy-unscoped` evidence item per old
observation. It uses `legacy_unknown` as the collection method and does not
invent a profile, collection timestamp, or source reference. Versions newer
than supported are rejected without mutation.

`SQLiteStorage.save_evidence()` stores a richer evidence item idempotently and
returns whether it added a row. `list_evidence(provider, resource, scope_id)`
requires an explicit scope and returns evidence with its measurements.
Conflicting values and separate scopes remain in history. Evidence and
measurement update/delete triggers enforce immutability. This evidence API is
separate from the original `QuotaStorage` resolved `QuotaStatus` API. Rich
assessment persistence is explicit: `rebuild_assessments(now, max_age,
limited_at_or_below)` replaces the derived projection in one transaction and
`get_assessment`/`list_assessments` read it. A new evidence insert invalidates
the affected assessment until the caller rebuilds with a freshness policy.
Read-only access to a v1 file exposes a synthesized `legacy-unscoped`
evidence view without migrating or changing the file.

## Lifecycle and limitations

Construct `SQLiteStorage("path/to/quotaweave.db")` or
`SQLiteStorage(":memory:")`. Close it explicitly or use it as a context
manager. SQLite connections are synchronous and scoped to the creating thread.
For inspection, `SQLiteStorage("path/to/quotaweave.db", read_only=True)` opens
an existing schema-version-1 or schema-version-2 file with SQLite URI `mode=ro`; saves and rebuilds
raise `PermissionError`, and missing or unsupported databases are not created
or migrated.
The schema stores one resolved status per normalized key. It does not yet
apply freshness-based authority changes, expose deletion/retention controls,
or retain a separate resolution-event audit log. In-memory storage still keeps
only current statuses.
