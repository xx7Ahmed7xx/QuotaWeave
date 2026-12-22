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

## D-010: LiteLLM bridge boundary

LiteLLM remains an optional integration. It owns its model requests, credentials, retries, cooldowns, and fallback execution. QuotaWeave supplies observations and explainable routing signals using stable non-secret profile/deployment identity and explicit provider quota scope. Use documented checks and caller/proxy response observations. Do not depend on undocumented LiteLLM internals; pin and contract-test supported versions. A provider with no accessible quota signal is unsupported/unknown, not guessed. Detailed integration remains subject to the roadmap's adapter/version acceptance criteria.

## D-011: Equal first-class SDK and local service

The reusable Python SDK and standalone local service with CLI and HTTP API are equal first-class product interfaces. They share the same domain model, application services, adapters, and storage ports; the service must not contain a second intelligence engine. The first usable product milestone is the SDK and CLI. The local API follows.

## D-012: Evidence is not a single quota number

Represent provider-reported evidence, published policy, dashboard-derived evidence, observed usage, and estimated/computed usage distinctly. Keep provenance, measurement, immutable observation, freshness, confidence, assessment, and routing signal separate. Never infer remaining quota from incomplete measurements. Preserve authority separately from freshness.

## D-013: Independent routing engine; optional gateway

Routing eligibility, constraints, ranking, and explainable route plans are a core independent capability usable without LiteLLM or a gateway. A later gateway may execute inference and consume routing plans, but the router must never depend on gateway code. Gateway dependencies remain optional.

## D-014: Credential boundary

Use OS credential stores by default, explicit deployment/environment-secret injection for headless operation, and explicit user-authorized imports. Do not silently scan for credentials. Keep credential values outside profiles, quota databases, logs, identifiers, telemetry, and exports. Do not build a custom portable encrypted vault in the first release. Dashboard scraping is deferred/experimental unless separately approved.

## D-015: Additive scoped evidence migration

Keep schema-v1 observations and their content IDs immutable. Schema v2 adds
separate evidence and typed-measurement tables; legacy rows are backfilled as
`legacy-unscoped` with unknown collection method and no fabricated metadata.
New evidence queries require explicit provider/resource/scope. The old
`QuotaStorage` status interface remains compatible. Persisted scoped assessment
resolution was initially deferred until its policy was specified; D-016
subsequently defined that policy and schema v2 now stores the rebuildable
assessment projection. M2 does not change source authority based on freshness.

## D-016: Initial evidence assessment order

The pure M2 assessment function ranks evidence kind first
(`provider_reported` > `dashboard_derived` > `observed` > `estimated` >
`published_policy` > `unknown`), then event timestamp, confidence, and stable
content identity. It applies caller-configured freshness only after selecting
the winner. A published policy or a limit without current used/remaining data
assesses as unknown. When limit and used are both present, assessment may
derive a non-negative remaining value for interpretation without changing the
immutable measurements. This initial policy is deterministic and does not
claim reservations or guarantee future availability.

## D-017: Scope identifiers are opaque

Provider and resource identifiers are normalized by trimming and case-folding.
Scope identifiers are trimmed but preserve case because provider-defined IDs
may be case-sensitive. Evidence identity, storage queries, and assessment keys
therefore distinguish `project:ABC` from `project:abc`. Callers must use the
provider's canonical scope ID when reading an account or project.

## D-018: Serialize shared SQLite connection access

The local HTTP service runs concurrent request handlers over the same
application and storage objects. `SQLiteStorage` therefore opens its
connection for cross-thread use and guards each public operation with one
reentrant lock. The lock covers complete read/write methods, including their
explicit transactions, so API requests cannot interleave operations on a
shared connection. SQLite remains synchronous; separate storage instances and
external processes continue to rely on SQLite transaction locking.

## D-019: Local HTTP API access policy

Implement the local API with the Python standard library and the existing
`QuotaWeave` application service. Binds are restricted to IPv4 loopback because
the built-in server does not provide TLS; a bearer token does not make a
cleartext remote bind safe. Local bearer authentication is optional; when
configured, the token must be at least 32 non-whitespace ASCII characters and
every endpoint requires constant-time comparison. The CLI accepts only the
name of an environment variable holding the token. Profiles may expose
credential references but never credential values. Request bodies are capped
at 64 KiB and request data is not logged. Remote access requires a separately
configured TLS proxy or secure tunnel outside this API server.

## D-020: Initial routing is advisory and explicit

The first routing engine is a pure provider-independent function over explicit
candidate snapshots. It filters by supplied assessment state, capabilities,
locality, and cost constraints, then applies deterministic priority, cost, or
locality ordering with stable candidate-ID tie breaks. Unknown availability is
excluded unless the caller opts in; stale and failure states remain excluded.
Plans explain selection and rejection but do not execute requests, reserve
quota, query assessment storage, or guarantee freshness. Proxy/gateway
integrations own execution and must treat plans as advisory signals.

## D-021: Proxy integrations filter while hosts execute

Keep a provider-independent routing integration contract that translates
platform candidate IDs to QuotaWeave route signals and returns eligibility,
ranked alternatives, and explanations. The first LiteLLM integration uses its
async routing plugin, the documented candidate filter. It removes candidates
only for explicit exhausted quota or explicit caller constraints, publishes
QuotaWeave ranking/explanation signals, and leaves native weights, priority,
health/cooldown handling, selection, execution, retries, and fallbacks to
LiteLLM. Unknown, stale, unsupported, failed, and unconfigured signals do not
hard-filter. If every mapped candidate is exhausted, fail open to preserve
LiteLLM's native behavior. The core does not depend on LiteLLM. A direct
custom-routing-strategy adapter may later consume the same contract, but is
not part of this milestone. Other proxies and the inference gateway remain
deferred.

## D-022: Optional gateway consumes advisory route plans

Keep inference execution in a separate optional `quotaweave[gateway]`
package layer. The gateway consumes an already-created M5 route plan and does
not change core, SDK, CLI, API, router, or proxy-plugin dependencies. The
initial adapter supports OpenAI-compatible chat completions over HTTPS, with
HTTP limited to loopback endpoints. Callers provide credentials directly;
QuotaWeave does not persist or resolve gateway credentials. Retries are
bounded and only transient classifications are retried; candidates are tried
in route order. Streaming may retry/fall back before output, but never after
bytes have been emitted. Provider-specific protocols and live integrations
remain future work.

## D-023: Release remediation hardening

Authenticated provider requests do not follow redirects, including same-origin
redirects. This avoids forwarding bearer credentials to a changed origin and
leaves any redirect response visible for explicit caller handling. The
optional gateway treats the selected route candidate's `resource` as the
authoritative outbound model; caller `model` payload values are overwritten.
Profile settings and credential references are defensively frozen, and
settings are checked again at serialization. Quota counts require exact
integers (booleans are rejected). Utilization for zero limit with positive
usage is undefined (`None`/JSON `null`). SQLite evidence history sorts decoded
timestamps by their UTC instant. These choices do not change SQLite schema or
core/optional dependency boundaries.

Schema-v1 migration validation remains synthetic schema-contract coverage.
Because no earlier installed QuotaWeave version with real quota observations
is known to exist, real historical installation migration has not been
independently verified and must not be claimed.

Gateway `fallback_used` means a candidate other than the route plan's selected
candidate succeeded. Route input order is not authoritative; the planner's
ranked order, including priority, selects the initial candidate. Unmapped
adapters remain visible as `adapter_unavailable` attempts.

## D-024: M9 first-release evidence ingestion

The first-release promise is limited to the implemented OpenAI project
configured-limit check, caller-supplied OpenAI response-header evidence,
local evidence/history and assessments, and advisory routing over supplied
candidates. Configured maxima are not current usage or remaining quota.
Provider-wide discovery, per-key discovery, automatic LiteLLM ranking, and
unsupported provider coverage are not claimed.

Rich evidence enters through `QuotaWeave.record_evidence()` or the matching
`POST /api/v1/evidence` endpoint. Both validate and preserve source/method,
profile/scope, timestamps, confidence, provenance and measurement data, then
use the existing immutable EvidenceStorage contract. The API adds no new
network boundary: it keeps the existing loopback-only bind, optional bearer
authentication, body cap and generic error response. Assessment rebuild
remains explicit because callers select freshness policy; new evidence
invalidates the affected projection until rebuild.

OpenAI admin configured maxima that explicitly name a one-minute or one-day
period carry `window_seconds=60` or `86400`. In particular,
`batch_1_day_max_input_tokens` and `max_requests_per_1_day` are daily configured
limits, not usage observations. This mapping follows the official project
rate-limit schema and does not infer consumption.
