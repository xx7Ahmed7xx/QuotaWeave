# Architecture

## Implemented layers

- `domain.models.QuotaStatus` is the provider-independent immutable status value. Provider/resource identifiers are stripped and case-folded; source, confidence, values, unit, and aware timestamps are validated.
- `core.engine.QuotaEngine` depends on the `QuotaStorage` protocol and defaults to `InMemoryStorage` only when no backend is supplied.
- `storage.contract` defines the resolved-status contract, save outcomes, and the optional observation-history protocol.
- `storage.memory.InMemoryStorage` is the reference for resolved-status reconciliation and also supports scoped evidence and assessment storage for SDK use.
- `storage.sqlite.SQLiteStorage` provides durable history and resolved state using Python's standard-library `sqlite3`.
- `adapters` defines the transport-independent provider contract and normalized outcomes. `OpenAIRateLimitAdapter` maps response headers into domain observations and has no HTTP or credential responsibilities.
- `application.QuotaWeave` is the shared SDK/CLI facade for explicit profiles, credentials, provider checks, status, validated rich-evidence ingestion and reads, and assessments. The CLI uses read-only SQLite for inspection commands and writable SQLite only for check persistence and assessment rebuilds.
- `api.LocalAPIServer` exposes versioned local JSON endpoints over the same application facade. It uses only the standard library and rejects non-loopback binds because it does not provide TLS. Optional bearer authentication protects local endpoints.
- `routing` ranks explicit deployment candidates using availability assessments and user constraints. It is advisory and never executes inference or reserves quota.
- `routing_integration` defines a provider-independent candidate translation, evaluation, and filtering contract. The first optional implementation is `integrations.litellm`; it filters only explicit hard constraints, publishes ranking/explanation signals, and leaves native selection and execution to LiteLLM.
- `profiles` stores versioned non-secret provider metadata in an explicitly selected JSON file.
- `credentials.SystemCredentialStore` delegates secret storage to a strict allowlist of platform-native keyring backends; environment variables may be referenced for headless deployment injection.

## Target module boundaries

The following module boundaries cover implemented services and approved future modules:

- `domain`: provider-independent identities, scopes, evidence, measurements, observations, freshness, assessments, and route-plan values. No provider SDK, web framework, SQLite, proxy, or credential-store imports.
- `application`: profile validation, credential references, collection/check services, assessment, and route-planning orchestration. Depend on ports/protocols, not concrete adapters.
- `profiles`: versioned non-secret provider/account/deployment metadata. Credential values are resolved separately.
- `credentials`: a narrow secret-store protocol with platform backends (Windows Credential Manager, macOS Keychain, Linux Secret Service) and explicit environment/deployment injection. Secure-store unavailability is reported clearly; no custom portable encrypted vault in the first release.
- `adapters.providers`: active provider quota/account checks and passive response observation, each declaring supported methods, dimensions, scopes, auth requirements, and error behavior.
- `adapters.proxies`: optional integration boundaries for LiteLLM and other proxies. These provide observations/signals without taking ownership of proxy request execution.
- `routing`: independent eligibility, constraints, ranking, and explainable route plans. It has no dependency on inference gateway code.
- `routing_integration`: a host-neutral contract that accepts opaque platform candidate IDs plus optional QuotaWeave route signals and returns a route plan, retained/excluded IDs, explanation, and fail-open state. It has no platform SDK dependency.
- `integrations.litellm`: optional `litellm` extra adapter. The SDK routing plugin implements LiteLLM's async `run(RoutingContext) -> RoutingContext` interface. It does not enter LiteLLM's model execution or credentials.
- `storage`: protocols plus in-memory and SQLite implementations. Credentials never enter quota storage. Redis is an optional implementation for distributed state/coordination.
- `interfaces.sdk`, `interfaces.cli`, and `interfaces.api`: thin entrypoints over the same application services.
- `gateway`: a separate optional `httpx` extra that consumes route plans and executes OpenAI-compatible inference requests. It owns bounded retries, ordered fallback, transformations, and streaming cancellation. The domain, SDK, CLI, API, router, and LiteLLM plugin do not import it.

The library and local service/API are first-class products and must share domain, application services, adapters, and storage protocols. Optional gateway or proxy dependencies must not be required to install/use the core, SDK, CLI, local API, or routing engine.

## SQLite schema versions 1 and 2

`schema_info` records the singleton schema version. `observations` holds immutable incoming statuses, with source, confidence, limit, usage, unit, observation/reset timestamps, normalized identifiers, and a content-derived SHA-256 primary key. A provider/resource/timestamp index supports history lookup. Triggers reject observation updates and deletes.

`resolved_statuses` has one row per normalized provider/resource pair. It references the winning observation and stores the resolution reason. Current statuses are joined from history, avoiding a separately serialized copy that could drift from the winning record.

Schema v2 is additive: it retains v1 tables and immutable observations without
changing IDs, adds `evidence_records` and multi-value `measurements`, and
backfills each v1 row as `legacy-unscoped` evidence with `legacy_unknown`
collection method. New evidence has explicit profile/scope, evidence kind,
collection method, event and collection timestamps, confidence, optional safe
provenance, and zero or more typed values. Evidence identity is stable and
content-derived. Scoped history reads require provider/resource/scope. The
original `QuotaStorage` methods still operate on v1 `QuotaStatus` rows.

Persisted scoped assessment rows store the selected evidence ID, state/reason, evaluation time,
and explicit freshness/limited thresholds. New scoped evidence invalidates only
its affected assessment. `rebuild_assessments(now, max_age, threshold)`
recreates all assessment rows transactionally from immutable history. Missing
measurements remain absent; an admin configured limit does not become used or
remaining. Freshness policy is explicit per rebuild and does not change source
authority.

Observation identity hashes normalized identifiers and all status values. Timestamps are normalized to UTC for the identity; equivalent offsets represent the same instant and are idempotent. The first inserted timestamp representation is retained. Every unique valid observation is kept, including a losing observation. `list_observations` returns history; `get` and `list_all` return resolved statuses.

## Transactions and recovery

Schema initialization and migration run in an explicit transaction. A new database is initialized at schema version 2 via the v1 migration; a future unsupported schema version fails initialization. Save uses `BEGIN IMMEDIATE`, inserts the observation, reconciles against the current winner, updates the resolved pointer if the incoming record wins, then commits. Any failure rolls back both history and resolution changes. New scoped evidence writes also use explicit transactions.

`rebuild()` reads all immutable observations, applies the same shared reconciliation function, and replaces resolved pointers in a transaction. A process restart reopens the database and reads the persisted winner and full observation history. File databases and `:memory:` are supported. Close connections explicitly or use the storage as a context manager.

## Reconciliation

Authority order is `provider_reported` > `observed` > `estimated` > `unknown`. Authority outranks time; at equal authority, newer timestamps win; then higher confidence. Equal authority/time/confidence uses a stable lexical tie-break over unit, limit, usage, and reset timestamp. Save returns accepted, retained, or unchanged with a reason. No freshness-based authority changes are implemented.

The new pure evidence assessment uses its own explicit M2 rank:
`provider_reported` > `dashboard_derived` > `observed` > `estimated` >
`published_policy` > `unknown`, then event time, confidence, and stable
evidence identity. Freshness is checked after winner selection and does not
alter authority. A policy/configured limit without current usage or remaining
assesses unknown. When both limit and used are present, assessment can derive
remaining for interpretation while preserving the original measurements.
Persisted scoped assessment rows are rebuildable from evidence history.

## Provider adapter boundary

The passive `OpenAIRateLimitAdapter` consumes caller-supplied response headers
and returns legacy `QuotaStatus` values. `OpenAIResponseEvidenceAdapter` maps
those same headers into scoped rich evidence. The separate
`OpenAIProjectRateLimitClient` performs an explicit bounded admin GET using a
caller-supplied credential, then calls the pure response parser. Published
policy input is caller-supplied and performs no scraping. The response-header
source reports per-response metadata, not cumulative billing or usage.

## LiteLLM routing integration

The implemented, optional SDK routing plugin and its tested version are
documented in `docs/litellm-bridge.md`. LiteLLM owns inference requests and
execution; the adapter applies only its documented candidate filter and
publishes QuotaWeave rank and explanation signals.

## Command-line boundary

CLI status/evidence/assessment inspection commands open an existing compatible
database read-only. `check` uses an explicit profile and writable SQLite
storage; `rebuild-assessments` explicitly updates the derived projection;
`serve` runs the local API over those same services.
Profile and credential commands use the shared application service and modify
only the selected profile file/credential backend. Only an explicit `check`
command calls a provider. The CLI does not automatically discover profiles,
environment files, or credentials.

## Local API boundary

`LocalAPIServer` exposes `/api/v1` JSON operations for health, non-secret
profiles, explicit checks, resolved statuses, history, scoped evidence
ingestion/reads, and assessments. Evidence ingestion accepts only typed
non-secret data under the existing body bound. It calls the shared `QuotaWeave` facade and returns typed provider
check outcomes. The standard-library server accepts only IPv4 loopback binds;
remote cleartext access is prohibited. A local bearer token can be supplied
through a named environment reference. Requests are not logged, bodies are
bounded to 64 KiB, and raw provider credentials never enter API payloads.

## Proxy routing integration boundary

The provider-independent `RoutingIntegration` contract and M5 planner own
eligibility, rank order, and explanations. A platform adapter translates its
candidate identifiers to optional `RouteCandidate` values and translates the
decision back to the platform's allowed filtering surface. The LiteLLM
adapter targets the SDK's routing-plugin contract (tested with LiteLLM
1.114.2). It removes candidates with explicit exhausted quota or failed
caller-supplied hard constraints, and publishes ranked IDs plus evidence,
scope, freshness, and reasons under `context.signals["quotaweave"]`.

LiteLLM's plugin API is an include/exclude filter, not a rank selector. The
native LiteLLM strategy still selects among retained candidates; QuotaWeave's
ranking is observable through signals but does not reorder LiteLLM's native
weights or priorities. Unknown, stale, unsupported, and failed quota checks,
and new/unmapped deployments, remain available to LiteLLM. If every known
candidate is exhausted, the plugin preserves the original pool so native
health checks, cooldowns, retries, and fallbacks remain responsible for
execution. A later strategy adapter can consume the same provider-independent
decision contract without changing the core. See `docs/litellm-bridge.md`.

## Optional inference gateway

`quotaweave.gateway` is a separate optional execution layer. Its initial
`OpenAICompatibleAdapter` sends chat-completion requests to online HTTPS
endpoints or HTTP loopback runtimes. Callers pass credentials directly to the
adapter; they are held in memory for request authorization and are not saved
to QuotaWeave storage. `QuotaWeaveGateway` consumes an existing M5 `RoutePlan`,
uses its ranked candidates, applies caller transforms, retries classified
transient errors within a configured bound, and falls back in route order.
It does not discover providers, resolve credentials, create route plans, or
reserve capacity. Stream retry/fallback is permitted only before the first
output byte; after output begins, the gateway returns a safe failure rather
than replaying or splicing another stream. Adapter clients created internally
must be closed with `aclose()`; injected HTTP clients remain caller-owned.

## Boundaries and limitations

The current engine remains independent of SQLite. The SQLite connection is synchronous and serializes operations across threads with a reentrant lock; external processes still coordinate through SQLite transactions. The v2 schema has profile/scope metadata but no profile foreign-key integration or scoped `QuotaStorage` status projection. Retention controls and resolution-event audit logs are absent. In-memory evidence history lasts only for the process lifetime. Additional proxy and inference-provider adapters remain future work. The gateway supports only the OpenAI-compatible chat-completion shape; it has no live-provider verification, credential resolver, built-in rate-limit policy, or non-OpenAI protocol adapters. Routing plans are advisory and do not reserve provider quota. Scope IDs are treated as opaque, trimmed values and preserve case; provider/resource identifiers are normalized case-insensitively. See `docs/MIGRATION_ASSESSMENT.md` before domain or schema work.
