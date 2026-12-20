# Roadmap

## Completed foundation

- Phase 1: provider-independent quota model, in-memory store, minimal engine.
- Phase 2A: validation, normalized identifiers, over-limit representation, storage protocol, and deterministic reconciliation.
- Phase 2B: SQLite history, resolved-state table, schema version 1, transactional saves, restart recovery, and rebuild.
- Phase 2C: project charter and architecture docs, agent procedures, health check, isolated worktree setup, and complete Apache 2.0 license text.

## Milestones

### Phase 3 — Provider adapter boundary

**Status: complete.** Acceptance criteria were verified with the full test suite and Ruff.

The implementation defines a transport-independent adapter protocol and normalized result/error types; parses OpenAI response rate-limit headers for request, token, and project-token dimensions; has synthetic normal, partial, malformed, over-limit, and persistence integration tests; adds no runtime dependency or credential handling; and documents data semantics and limitations. The parser accepts headers and an observation timestamp; callers own HTTP and retry behavior. No live request is made.

### Phase 4 — Operational interfaces

**Status: complete.** Implemented a stdlib read-only CLI with `list`, `show`, and `history` commands over SQLite. It refuses missing or unsupported databases without creating or migrating them. Tests cover output, missing data/database, and read-only storage behavior. No HTTP API was added.

### Phase 5 — Project acceptance

**Status: complete.** Verified a clean temporary virtual environment can build and install the wheel without runtime dependencies, import the public modules, and launch the installed CLI. Added a mocked provider-header-to-SQLite-to-CLI integration test. The complete suite and Ruff pass. Live provider calls remain outside acceptance because the adapter intentionally accepts caller-provided headers and owns no network transport or credentials.

### Later

Consider retention and audit controls, freshness/staleness policy, optional shared storage, and routing/forecasting only after their semantics and user needs are specified. Redis, routing, and forecasting are not current implementation claims.
