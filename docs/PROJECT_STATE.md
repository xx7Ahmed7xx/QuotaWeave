# Project state

## Verified baseline

The Phase 2A/2B/2C baseline is committed on `main` at `ffcf2d0` (`chore: establish autonomous development foundation`), followed by workflow, provider adapter, CLI, and acceptance milestones. Latest committed code: `c6daeb2`. M0 architecture reconciliation is complete: 66 tests pass, Ruff is clean, and `git diff --check` passes. M1 profiles and credential management is next. The owner-approved product mandate defines a full provider-independent intelligence platform. Earlier bridge/design docs were preserved and aligned, not discarded. The repository uses one permanent working directory; OpenCode is optional and temporary worktrees are reserved for genuine parallel implementation.

## Implemented

Current implementation: domain model and validation; in-memory backend; `QuotaStorage` protocol and `QuotaEngine`; SQLite schema version 1 with immutable observations, content identity, indexed history lookup, resolved winner pointers and reason, transaction handling, rebuild, read-only access, and file/`:memory:` lifecycle; transport-independent adapter contract; OpenAI request, token, and project-token response-header parsing; read-only CLI for current statuses and observation history.

## Not implemented

Not implemented yet: profiles and credential management; active quota/account checks; broader provider adapters and evidence/assessment model; usage calculation; local HTTP API; independent routing; proxy integrations; optional gateway; Redis; retention/audit controls. See the approved M0–M8 roadmap. Some provider quotas may remain unknowable and must be represented as unsupported/unknown.

## Working agreements

Preserve existing uncommitted work. Run `scripts/health-check.ps1` before handoff. Assign explicit task ownership and avoid concurrent edits to the same files. Never copy or discard changes implicitly.
