# Project state

## Verified baseline

The Phase 2A/2B/2C baseline is committed on `main` at `ffcf2d0` (`chore: establish autonomous development foundation`), followed by workflow, provider adapter, CLI, acceptance, and M0 architecture reconciliation. Latest committed code/docs: `a6ed0f5`. M0 and M1 implementation are complete in the working tree. M1 adds versioned non-secret profiles, explicit credential references/import, environment injection, and fail-closed system-store integration. Latest M1 checks: 90 tests pass, Ruff clean, `pip check` clean, and installed CLI help succeeds. This Windows automation session selected the native backend, but a real write failed with WinError 1312 because it has no interactive logon session; macOS/Linux native writes are also unverified here. M2 provider intelligence and adapters is next. The owner-approved mandate defines the full product target. The repository uses one permanent working directory; OpenCode is optional and temporary worktrees are reserved for genuine parallel implementation.

## Implemented

Current implementation: domain model and validation; in-memory backend; `QuotaStorage` protocol and `QuotaEngine`; SQLite schema version 1 with immutable observations, content identity, indexed history lookup, resolved winner pointers and reason, transaction handling, rebuild, read-only access, and file/`:memory:` lifecycle; transport-independent adapter contract; OpenAI request, token, and project-token response-header parsing; read-only CLI for current statuses and observation history.

## Not implemented

Not implemented yet: provider quota/account checks; broader provider adapters and evidence/assessment model; usage calculation; local HTTP API; independent routing; proxy integrations; optional gateway; Redis; retention/audit controls. M1 is implemented but not yet committed; provider checks are not implemented. See the approved M0–M8 roadmap. Some provider quotas may remain unknowable and must be represented as unsupported/unknown.

## Working agreements

Preserve existing uncommitted work. Run `scripts/health-check.ps1` before handoff. Assign explicit task ownership and avoid concurrent edits to the same files. Never copy or discard changes implicitly.
