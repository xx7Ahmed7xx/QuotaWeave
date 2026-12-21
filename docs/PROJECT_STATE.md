# Project state

## Current branch and milestone

The working branch is `main`. M0 and M1 are committed. M2 provider intelligence
is implemented and verified; its changes are currently uncommitted and pending
the milestone commit. M3 SDK and standalone CLI is next.

## Implemented and verified before current M2 work

- Provider-independent `QuotaStatus`, `QuotaStorage`, in-memory reconciliation,
  SQLite schema v1 observation history, transactions, rebuild and CLI.
- Versioned non-secret profiles and explicit credential references/import.
- M1 verification: 90 tests passed, Ruff clean, `pip check` clean. Native
  Windows credential write was not possible in the automation session because
  Windows reported no interactive logon session; macOS/Linux native writes
  remain unverified here.

## M2 implemented

- New domain values distinguish evidence kinds, collection methods, typed
  optional measurements, freshness and assessments.
- SQLite v2 is additive: preserves v1 rows/IDs and backfills explicit
  `legacy-unscoped` evidence; new scoped evidence and measurements are
  immutable, idempotent, transactionally persisted, and queryable by explicit
  provider/resource/scope. Derived scoped assessments persist separately,
  invalidate on new evidence, and rebuild transactionally with explicit
  freshness policy.
- Existing response-header parser remains supported. The richer passive
  evidence adapter wraps it and attaches explicit profile/scope context. The
  OpenAI admin client reports configured limits only and does not invent usage
  or remaining quota. Retry behavior is bounded and skips auth/invalid-response
  failures. Published policy input is explicit, with no scraping.
- Pending: SDK/profile-to-credential check orchestration and additional
  provider adapters; API and routing are later milestones. No live provider
  check has been made.

## Verification for current M2 changes

Verification: Python 3.13.5, pytest 140 passed, Ruff clean, `git diff --check`
passed, `pip check` clean, package imports passed, and health check passed.
Provider tests use fake transports; no live provider call was made. Migration
coverage includes v1 preservation/idempotency, explicit scopes, reopen,
rollback, assessment rebuild rollback, and read-only compatibility.

## Next

M3 will expose profile-backed checks, evidence/history, and assessments through
stable Python services and CLI commands. The current active client still
requires an explicit credential argument until that orchestration is added.
See [ROADMAP.md](ROADMAP.md) and [MIGRATION_ASSESSMENT.md](MIGRATION_ASSESSMENT.md).
