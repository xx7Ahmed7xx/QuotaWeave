# Roadmap

## Completed foundation

- Phase 1: provider-independent quota model, in-memory store, minimal engine.
- Phase 2A: validation, normalized identifiers, over-limit representation, storage protocol, and deterministic reconciliation.
- Phase 2B: SQLite history, resolved-state table, schema version 1, transactional saves, restart recovery, and rebuild.
- Phase 2C: project charter and architecture docs, agent procedures, health check, isolated worktree setup, and complete Apache 2.0 license text.

## Next phases

### Phase 3 — Provider adapter boundary

Design an adapter protocol and normalized error/result types. Implement one adapter with mocked tests. Keep credentials outside the repository and provider SDKs optional.

### Phase 4 — Operational interfaces

Evaluate a read-only API and/or CLI over the engine and storage contracts. Define authentication and deployment requirements before implementation.

### Later

Consider retention and audit controls, freshness/staleness policy, optional shared storage, and routing/forecasting only after their semantics and user needs are specified. Redis, routing, and forecasting are not current implementation claims.
