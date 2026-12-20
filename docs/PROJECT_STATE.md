# Project state

## Verified baseline

The Phase 2A/2B/2C baseline is committed on `main` at `ffcf2d0` (`chore: establish autonomous development foundation`), followed by the workflow revision. Phase 3 adds the first transport-independent provider adapter. Phase 4 adds a read-only SQLite inspection CLI. Latest verification: 65 tests pass and Ruff is clean. The installed CLI entry point was exercised against a temporary database. The repository uses one permanent working directory; OpenCode is optional and temporary worktrees are reserved for genuine parallel implementation.

## Implemented

Domain model and validation; in-memory backend; `QuotaStorage` protocol and `QuotaEngine`; SQLite schema version 1 with immutable observations, content identity, indexed history lookup, resolved winner pointers and reason, transaction handling, rebuild, read-only access, and file/`:memory:` lifecycle; transport-independent adapter contract; OpenAI request, token, and project-token response-header parsing; read-only CLI for current statuses and observation history.

## Not implemented

Additional provider adapters, Redis, HTTP API, routing, forecasting, freshness-based reconciliation, retention controls, and resolution-event audit history.

## Working agreements

Preserve existing uncommitted work. Run `scripts/health-check.ps1` before handoff. Assign explicit task ownership and avoid concurrent edits to the same files. Never copy or discard changes implicitly.
