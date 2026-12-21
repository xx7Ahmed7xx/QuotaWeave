# Domain and SQLite migration impact assessment

Status: M0 assessment; no domain or schema migration is implemented here.

## Current domain and storage

`QuotaStatus` is an immutable observation-shaped value containing normalized
provider/resource, integer limit and used values, one unit, observation/reset
timestamps, one of four sources, and confidence. It combines a measurement and
some provenance and has no profile, credential, account/project scope,
collection method, source reference, freshness, evidence record, multi-value
measurement set, or assessment state.

`QuotaEngine` calls a `QuotaStorage` protocol for one current result per
provider/resource. `InMemoryStorage` reconciles current statuses. SQLite schema
version 1 stores immutable `observations` keyed by a content hash and one
`resolved_statuses` pointer per provider/resource. Its authority, timestamp,
confidence, and deterministic tie-break policy must remain explicit. SQLite
tests cover transactions, history, recovery, concurrency, idempotency, and
read-only inspection.

## Compatibility gaps for approved scope

- The current key `(provider, resource)` merges two profiles or accounts for
  the same provider/resource.
- A provider result is one flat status; multiple dimensions and measurement
  types from one collection cannot share an evidence parent.
- Source enum cannot distinguish live endpoint, response header, published
  policy, dashboard, observed usage, and estimated usage.
- `observed_at` does not distinguish provider event time from collection time.
- There is no source endpoint/document/version, profile/deployment identity,
  provider quota scope, freshness threshold, assessment, or routing signal.
- Current resolved authority mixes source rank, time, confidence and
  tie-breaking. Future freshness must be assessed separately and must not
  silently alter source authority.
- SQLite table key/queries and public `get(provider, resource)` can become
  ambiguous when multiple profiles/scopes exist.

## Safe migration strategy to investigate and use

Do not rewrite or delete schema v1 history. Before an implementation migration,
write a versioned target schema and migration tests against copies of real
schema-v1 fixtures. Preferred direction is an additive, transactional v2
migration that:

1. Preserves every v1 observation ID and original value/source/timestamp. No
   historical row is silently normalized into a different measurement.
2. Adds normalized evidence/collection records and multi-dimensional
   measurement records. Backfill each v1 status as one legacy evidence item
   and one measurement, with `scope=legacy-unscoped`, `method=legacy_unknown`,
   and no invented profile, account, collection time, or source reference.
3. Uses non-secret stable profile/deployment IDs and explicit scope keys in
   new records. Credential values remain in credential stores.
4. Rebuilds derived assessment/resolution state from preserved evidence and
   measurements. Keep a compatibility read path for old SDK calls when the
   requested provider/resource is unambiguous; return an explicit ambiguity
   result/error once multiple scoped candidates exist rather than choosing
   silently.
5. Makes each migration atomic, sets the schema version only after all data
   and indexes are valid, and rolls back fully on injected failures.
6. Provides explicit `backup -> migrate -> validate -> reopen` procedures.
   Keep schema-v1 fixtures and verify history counts, hashes, raw values,
   winners, and reconciliation reasons before/after.

This direction needs refinement before implementation. In particular, the
target must decide whether existing observations remain the canonical legacy
table with linked new measurement rows or are copied into a normalized v2
evidence model with v1 retained as immutable archive. Avoid a premature table
rewrite. A dual-read compatibility period may be necessary.

## Required migration tests

- New schema initialization and v1-to-v2 upgrade are idempotent and
  transactional.
- Version 1 databases with empty, normal, over-limit, duplicate, conflicting,
  and multiple provider/resource observations retain all data and stable IDs.
- Crash/failure at each migration stage leaves either valid v1 or valid v2,
  never a partially upgraded schema.
- Reopened migrated DB returns equivalent legacy statuses and history; new
  scoped profiles do not collide with legacy records or each other.
- A query that becomes ambiguous fails clearly and provides disambiguation
  options.
- Unsupported future schema versions remain untouched and are rejected.
- Migration/rebuild never inserts credentials into database, logs, or test
  output.

## M0 constraint

M0 changes documentation only. Implement domain/profile work in M1, and do not
change SQLite schema until the domain model and this target migration strategy
are refined and reviewed as part of the relevant milestone.
