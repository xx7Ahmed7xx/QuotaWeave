# Architecture

## Layers

- `domain.models.QuotaStatus` is the provider-independent immutable status value. Provider/resource identifiers are stripped and case-folded; source, confidence, values, unit, and aware timestamps are validated.
- `core.engine.QuotaEngine` depends on the `QuotaStorage` protocol and defaults to `InMemoryStorage` only when no backend is supplied.
- `storage.contract` defines the resolved-status contract, save outcomes, and the optional observation-history protocol.
- `storage.memory.InMemoryStorage` is the simple reference for current-status reconciliation.
- `storage.sqlite.SQLiteStorage` provides durable history and resolved state using Python's standard-library `sqlite3`.
- `adapters` defines the transport-independent provider contract and normalized outcomes. `OpenAIRateLimitAdapter` maps response headers into domain observations and has no HTTP or credential responsibilities.
- `cli` is a read-only inspection interface over SQLite. Its connection uses SQLite URI `mode=ro`, validates the existing schema, and cannot initialize or mutate a database.

## SQLite schema version 1

`schema_info` records the singleton schema version. `observations` holds immutable incoming statuses, with source, confidence, limit, usage, unit, observation/reset timestamps, normalized identifiers, and a content-derived SHA-256 primary key. A provider/resource/timestamp index supports history lookup. Triggers reject observation updates and deletes.

`resolved_statuses` has one row per normalized provider/resource pair. It references the winning observation and stores the resolution reason. Current statuses are joined from history, avoiding a separately serialized copy that could drift from the winning record.

Observation identity hashes normalized identifiers and all status values. Timestamps are normalized to UTC for the identity; equivalent offsets represent the same instant and are idempotent. The first inserted timestamp representation is retained. Every unique valid observation is kept, including a losing observation. `list_observations` returns history; `get` and `list_all` return resolved statuses.

## Transactions and recovery

Schema initialization and migration run in an explicit transaction. A new database is initialized at schema version 1; a future unsupported schema version fails initialization. Save uses `BEGIN IMMEDIATE`, inserts the observation, reconciles against the current winner, updates the resolved pointer if the incoming record wins, then commits. Any failure rolls back both history and resolution changes.

`rebuild()` reads all immutable observations, applies the same shared reconciliation function, and replaces resolved pointers in a transaction. A process restart reopens the database and reads the persisted winner and full observation history. File databases and `:memory:` are supported. Close connections explicitly or use the storage as a context manager.

## Reconciliation

Authority order is `provider_reported` > `observed` > `estimated` > `unknown`. Authority outranks time; at equal authority, newer timestamps win; then higher confidence. Equal authority/time/confidence uses a stable lexical tie-break over unit, limit, usage, and reset timestamp. Save returns accepted, retained, or unchanged with a reason. No freshness-based authority changes are implemented.

## Provider adapter boundary

Adapters consume provider data supplied by a caller and return `AdapterResult` observations or a typed `AdapterError`. The first adapter parses OpenAI response rate-limit headers for requests, tokens, and project-scoped tokens. Reset values are durations relative to the supplied aware observation time. It does not make requests, retry, log headers, or handle credentials. OpenAI documents these headers as per-response rate-limit metadata; they do not represent cumulative billing or usage.

## Command-line boundary

The CLI provides `list`, `show`, and `history` commands that return JSON. It requires an existing compatible database and opens it read-only. It cannot create a database, migrate a schema, save observations, or rebuild resolved state.

## Boundaries and limitations

The engine remains independent of SQLite. The SQLite connection is synchronous and intended for use by the creating thread. The current schema has no retention controls or resolution-event log. In-memory storage does not keep observation history. Additional provider adapters, HTTP API, Redis, routing, and forecasting are outside the implemented foundation.
