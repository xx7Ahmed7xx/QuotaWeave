# Project state

## Current branch and milestone

The working branch is `main`. M0–M6 are committed and verified. M7 is
implemented and verified in the current working tree.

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

## M3 — Python SDK and CLI complete

`QuotaWeave` is the shared SDK/CLI application service. It resolves explicit
profile credential references, runs the OpenAI active check, persists evidence,
and exposes status/history/evidence/assessment operations. CLI commands now
include `check`, `evidence`, `assessment`, and `rebuild-assessments`; core
status/profile/credential commands are routed through the service. The wheel
was built using the unchanged declared requirements and installed into fresh
environments outside the checkout. Full test suite, Ruff, SDK import, CLI,
metadata, and dependency checks passed under Python 3.11.9, 3.12.10, and 3.13.5.
No live provider request was made. See [compatibility.md](compatibility.md).

## M4 — Local HTTP API complete

`LocalAPIServer` wraps the SDK service with versioned JSON endpoints for
health, profiles, provider checks, statuses, history, evidence, and
assessments. It uses the standard library, rejects non-loopback binds because
it has no TLS, and supports optional environment-referenced bearer auth for
local access. `SQLiteStorage` serializes operations across API worker threads.
Verification: `pytest -q` — 155 passed; Ruff clean; `pip check` clean; and
`git diff --check` passed. API integration tests used a fresh explicit
`--basetemp` and authorized loopback access. No external provider request was
made. See [api.md](api.md).

## M5 — Independent routing complete

The pure route planner filters candidate snapshots by assessment state and
explicit constraints, ranks eligible candidates deterministically, and
returns per-candidate evaluations preserving evidence, scope, freshness, the
applied preference, and rejection reasons. It is advisory and does not reserve
quota or execute inference. Full suite: 164 passed; Ruff and `pip check` clean.
The suite used authorized loopback access for existing API tests. No live
provider calls were made. See [routing.md](routing.md).

## M6 — LiteLLM routing integration complete

The provider-independent `RoutingIntegration` contract evaluates host
candidate IDs through M5 plans. The optional LiteLLM adapter implements its
documented async routing-plugin surface and is constrained to LiteLLM
1.114.2's compatible range. Explicit exhausted quota and caller constraints
may filter; unknown, stale, failed, unsupported, and unmapped candidates stay
in the pool. All-exhausted pools fail open. LiteLLM retains native selection,
health/cooldown, execution, retry, and fallback control. Optional integration
tests ran against actual `RoutingContext` and `Router` behavior. Full suite,
with optional extra: 178 passed. Core-only suite: 170 passed, eight optional
tests skipped. Ruff, `pip check`, and diff check passed. No provider request
was sent.

See [ROADMAP.md](ROADMAP.md) and [MIGRATION_ASSESSMENT.md](MIGRATION_ASSESSMENT.md).

## M7 — Optional inference gateway (implementation complete; verification recorded)

Added a separately installable `gateway` extra with an OpenAI-compatible
async HTTP adapter and a plan-consuming execution layer. The adapter supports
HTTPS remote endpoints and loopback-only HTTP, explicit in-memory caller
credentials, bounded timeout/transport/429/5xx retries, and safe failure
classification. The gateway applies optional transforms, follows ranked route
fallbacks, supports byte streaming, and does not retry/splice after emitting
stream output. It does not change core/SDK/CLI/API/routing/LiteLLM dependencies.

Verification on Python 3.13.5/Windows x64 used an isolated
`quotaweave[gateway]` environment from official PyPI: gateway tests passed
(10); full suite passed (180) with eight LiteLLM tests skipped because that
extra was absent; Ruff and `pip check` passed. Core-only `.venv` suite passed
(170) with the gateway test module and eight LiteLLM tests skipped. The first
gateway run caught an early-stream fallback condition; it was fixed and the
final rerun passed. All HTTP requests used httpx mock transports; live
inference is unverified. See [gateway.md](gateway.md).
