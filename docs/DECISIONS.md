# Architecture decisions

## D-001: Provider-independent domain

Quota types and the engine do not import provider SDKs or LiteLLM. Provider-specific integrations remain at adapter boundaries.

## D-002: Authority before recency

The current fixed reconciliation order is source authority, timestamp, confidence, then deterministic lexical tie-break. This prevents an estimate from replacing provider-reported status. No freshness-based override is applied.

## D-003: Separate observation history from resolved state

SQLite persists every unique valid observation in an immutable history table and stores one pointer to the winner per normalized key. Conflicts remain queryable; the current view is rebuildable.

## D-004: Stable idempotency identity

Observation identity is SHA-256 over canonical content and UTC-normalized timestamp instants. Equivalent offset representations deduplicate. Repeating a submission creates no new row.

## D-005: SQLite first persistent backend

Use stdlib `sqlite3` as the reference persistent backend, avoiding runtime dependencies. Schema changes are versioned and future unsupported versions are rejected.

## D-006: Transactional save and rebuild

Use explicit `BEGIN IMMEDIATE` transactions. A save's history and winner changes commit or roll back together. Rebuild replaces resolved pointers atomically without mutating history.

## D-007: Single-folder development with temporary isolation

Codex is the primary implementation agent in the single permanent repository. OpenCode is optional and normally reviews sequentially without editing the same files. Use a temporary branch and worktree only for genuine parallel implementation, with explicit task ownership and verified integration.

## D-008: Transport-independent first provider adapter

Provider adapters parse caller-supplied provider data and do not own network transport, credentials, or retry policy. The first adapter parses OpenAI response rate-limit headers using only the standard library. This establishes and tests the boundary without adding an SDK dependency or making live requests.

## D-009: Read-only CLI for local operations

Choose a standard-library CLI over an HTTP API for the first operational interface. It lists resolved statuses and observation history using SQLite read-only mode, so inspection cannot create, migrate, or mutate user databases.
