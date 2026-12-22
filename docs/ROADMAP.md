# Approved roadmap

All milestones are ordered by dependency. M0–M9 are complete within their
documented platform and evidence limits. M10 cross-platform CI infrastructure
is implemented, with its first matrix execution pending. Future scope below
is approved by the product mandate, not a claim that it has shipped.

## M0 — Architecture and domain alignment

**Status: complete.** Documentation-only reconciliation and migration-impact review are verified.

**Acceptance criteria**

- Charter reflects SDK and standalone local service/API as first-class products.
- Architecture records module/dependency boundaries, independent routing, and
  later optional inference gateway.
- Decisions record credential boundary, evidence model, service/SDK parity,
  routing/gateway separation, and optional proxy integrations.
- Roadmap contains M0–M8 with dependencies and testable acceptance criteria.
- Project state/build log distinguish implemented behavior from approved scope.
- A migration-impact document inventories schema/domain incompatibilities and
  states a safe backward-compatible migration sequence.
- Existing tests and Ruff pass; no core/schema change is included in M0.

## M1 — Profiles and credential management

**Status: complete.** Versioned non-secret profiles, explicit credential references/import, environment references, and fail-closed system-store integration are verified. Native store write verification remains limited on this automation host: Windows backend discovery succeeded but Credential Manager write failed because no interactive logon session exists; macOS and Linux native stores were not available here.

Create versioned provider/account/deployment profile metadata and validation.
Implement credential-store protocol, Windows Credential Manager, macOS
Keychain, Linux Secret Service when available, and explicit environment or
deployment-secret injection for headless environments. Add explicit profile
and credential CLI operations (hidden input, import by explicit path, redact
all outputs). Never silently discover `.env` files. Do not include a custom
portable encrypted vault in the first release.

**Acceptance criteria**

- Multiple profiles/credentials/scopes validate with stable non-secret IDs.
- Profile export contains only metadata and credential references.
- Secrets are absent from SQLite, logs, exceptions, test snapshots, and
  exported files; redaction tests cover failure paths.
- Backends fail clearly and safely when unavailable; no plaintext fallback is
  silent. Windows, macOS, Linux desktop, and headless injection behavior have
  platform-appropriate tests or documented verification limits.
- Explicit `.env`/config import is opt-in and does not modify the source file.
- Existing library/storage behavior remains compatible.

## M2 — Provider intelligence engine and adapters

**Status: complete.** Evidence/measurement and assessment models, additive
SQLite v2 history/assessment projection, bounded HTTP checks, source matrix,
and OpenAI passive/active adapters have mocked contract coverage. No live
provider behavior is claimed. Profile-to-credential application orchestration
is part of M3.

The documented source inventory is in
[`provider-capabilities.md`](provider-capabilities.md). It distinguishes
implemented parser/check behavior from documented sources awaiting adapters.

Add the provider-independent evidence, measurement, collection, freshness,
assessment, and capability models. Implement adapter ports for active
documented quota/account checks and passive response observation. Support
provider-reported, published policy, dashboard-derived (experimental),
observed, and estimated evidence distinctly. Add a provider capability/source
matrix; start with integrations having a documented source and test contract.

**Acceptance criteria**

- Multi-dimensional units, scopes, time windows, reset semantics, collection
  timestamps, provenance, and confidence are explicit.
- Incomplete data never fabricates remaining quota; unknown/unsupported,
  stale, temporarily unavailable, auth failure, limited and exhausted are
  distinct results.
- Retry behavior is bounded, respects `Retry-After`, and does not loop on
  invalid credentials.
- Adapters have mocked contract tests for success, malformed data, auth,
  throttling, outage, partial data, reset handling, and schema drift.
- Published policy and computed usage are never represented as live provider
  remaining quota. Live behavior is reported unverified absent real authorized
  tests.

## M3 — Python SDK and standalone CLI (first usable release)

**Status: complete.** The shared `QuotaWeave` application facade, profile-backed
OpenAI project checks, scoped evidence/assessment access, in-memory rich
storage, and CLI `check`/`evidence`/`assessment`/rebuild commands are
implemented. The built wheel was installed and tested in fresh environments
outside the checkout under Python 3.11.9, 3.12.10, and 3.13.5. See the
[compatibility matrix](compatibility.md).

Expose stable public services for profiles, checks, observations, assessments,
history, and credential references. Provide user workflows to configure
profiles, run checks, view source/freshness, and inspect history. The CLI
reuses application services and supports file/in-memory SQLite workflows.

**Acceptance criteria**

- An individual can install and use QuotaWeave without an application,
  proxy, or hosted account.
- SDK and CLI share the same services and behavior.
- Install, import, profile, check, status, error, and read-only/history paths
  are documented and tested in a clean environment.
- No credential value is printed; sensitive error cases are redacted.
- Wheel metadata and declared runtime dependencies install and validate in
  fresh environments across the supported Python versions.

## M4 — Local service and HTTP API

**Status: complete.** A standard-library API wraps the shared application
facade. API v1 contracts, loopback access, local optional authentication,
error behavior, and threaded SQLite access are verified by tests.

Provide an optional local service over the same application services. Define
local authentication/access policy, bind defaults, API versioning, lifecycle,
health, and error contracts. No second intelligence engine.

**Acceptance criteria**

- API contract tests cover profiles, checks, assessments, history, and error
  states without requiring external provider access.
- Service uses safe local defaults and does not expose credentials in payloads
  or logs.
- Non-loopback binds are rejected because the built-in service has no TLS;
  optional local bearer authentication uses an explicit environment reference.
- SQLite operations used by concurrent handlers are serialized safely.
- SDK/CLI and HTTP API produce consistent assessments from the same state.
- Web framework dependencies are optional if they are not needed by the core.

## M5 — Independent routing decision engine

**Status: complete.** The pure route planner ranks explicit candidates using
assessment state, capability, locality, cost, and priority constraints. It
returns stable ranked alternatives and candidate-specific rejection reasons;
it does not execute inference or reserve quota.

Add deployment candidates, eligibility constraints, ranking, user
preferences, cost/capability/locality inputs, and explainable route plans.
Support local models and online providers. Do not execute inference requests.

**Acceptance criteria**

- Router operates without LiteLLM and without gateway dependencies.
- Deterministic tests cover eligible/ineligible/unknown/stale candidates,
  constraints, ranking, ties, policy overrides, local/cloud choices, and no
  eligible destination.
- Every route plan explains selected and rejected candidates with evidence,
  scope, freshness, and applied policy.
- Concurrent/stale quota checks cannot be represented as guaranteed
  reservations.
- Route plans explicitly state that availability is advisory and provide the
  selected candidate, ranking, and reasons for rejected candidates.

## M6 — LiteLLM and other proxy integrations

**Status: complete for LiteLLM 1.114.2.** A provider-independent integration
contract is implemented, with an optional LiteLLM routing plugin that
preserves host-native selection and execution. Other platforms remain future
integrations.

Add optional integrations that connect stable proxy deployment identities to
profiles and provide observations/routing signals. Proxies retain request
execution, credentials, retries, cooldowns, and fallback behavior.

**Acceptance criteria**

- Each supported proxy/version is explicitly documented and contract-tested.
- Integrations use documented extension points and do not rely on undocumented
  internals or extract raw keys from process memory.
- The LiteLLM adapter implements the documented async routing plugin surface
  and is tested against the exact optional integration dependency version
  recorded in `docs/litellm-bridge.md` and `docs/compatibility.md`.
- QuotaWeave publishes ranking/explanation signals and applies hard filters
  only for explicit exhaustion or explicit constraints; LiteLLM continues
  native selection, cooldowns, request execution, retries, and fallbacks.
- Unknown, stale, unsupported, failed, or unmapped quota signals preserve the
  host candidate pool. An all-exhausted pool fails open to native host policy.
- No custom routing-strategy selection, other proxy adapter, or gateway is
  included in M6.
- Mocked end-to-end tests cover observations, correlation, decisions/logging,
  errors, and redaction.
- Integration dependencies are optional and absent from core installs.

## M7 — Optional inference gateway

**Status: implemented and tested.** `quotaweave[gateway]` provides a separate
OpenAI-compatible adapter and execution layer over M5 route plans. It supports
bounded retries, ordered fallback, transformations, streaming, cancellation,
and safe error reporting. It does not affect the core dependency set.

**Acceptance criteria**

- Gateway installs independently as an optional extra.
- Streaming, cancellation, timeout, retry, transformation, and fallback tests
  cover supported execution adapters.
- Core/SDK/CLI/API/routing work with gateway dependencies absent.
- Credentials are caller-supplied and never persisted by gateway code; remote
  endpoints require HTTPS and cleartext is restricted to loopback.

## M8 — Production readiness and full acceptance

**Status: complete on the documented Windows x64/Python matrix.** The
committed wheel was installed in fresh environments for Python 3.11.9,
3.12.10, and 3.13.5, with the gateway extra enabled. All tests, Ruff,
dependency checks, installed SDK imports, and CLI checks passed. Resolved
optional dependency sets were audited against the PyPI advisory database.
Detailed evidence and platform limits are in `docs/compatibility.md` and
`docs/PROJECT_STATE.md`.

**Acceptance criteria**

- Full suite and Ruff pass against installed wheels on all declared/tested
  Python versions; optional LiteLLM contract tests and all other mocked
  integration/E2E tests pass in their documented supported environments.
- PyPI advisory scans found no known vulnerabilities in audited resolved
  runtime, gateway, development, and LiteLLM dependency sets.
- Fresh wheel installation, package metadata/dependencies, SDK import path,
  CLI help, SQLite/API/routing/gateway tests, and documented examples are
  checked.
- Platform and live-provider limits are explicit. Mock tests are not claimed
  as live provider verification.

## M9 — Product validation and first-release usability

**Status: complete on Windows x64/Python 3.13.5.** M9 defined an accurately
scoped first-release promise, completed the supported OpenAI evidence
ingestion workflow, validated a fully mocked first-use example, and verified
the exact implementation commit's package.

**Acceptance criteria**

- Product documentation consistently distinguishes configured limits,
  response-observed rate-limit evidence, usage, remaining capacity, and
  unknown/stale assessment states. No unsupported provider or automatic
  per-key discovery is claimed.
- `QuotaWeave` exposes a validated rich evidence ingestion operation that
  preserves scope, profile, provenance, source/method, timestamps, confidence,
  and measurements. New evidence invalidates the affected assessment and the
  caller explicitly rebuilds using a freshness policy.
- The local API offers a corresponding bounded evidence-ingestion operation
  under its existing loopback and optional bearer-auth policy, or documents a
  specific reason to defer it.
- OpenAI configured limit parser preserves documented minute/day window
  semantics and continues to distinguish configured maximum from observed
  consumption.
- A runnable mocked example demonstrates install/configuration, a mocked
  configured-limit check, passive response-header parsing and ingestion,
  persistence, assessment rebuild, and unknown/stale interpretation without
  real credentials or provider access.
- Wheel from the exact release candidate installs outside the checkout;
  metadata, import paths, SDK, CLI, core and optional dependencies, full tests,
  Ruff and `pip check` are verified. Skips are reported as skips. Platform and
  real historical schema-v1 migration limitations remain explicit.

M9 evidence: wheel from commit `3bf6486413972a99af452eda5371ea459ce26d14`
installed into a fresh external environment with `dev`, `gateway`, and
`litellm` extras; full suite **212 passed, 0 skipped**, installed SDK path,
CLI help, mocked first-use example, Ruff, and `pip check` all passed. Exact
wheel hash and platform limits are in [compatibility.md](compatibility.md).

**Dependencies and boundaries**

- Builds on M1–M8 profile, evidence, storage, API, routing, and packaging
  contracts; no schema migration is required by the current ingestion API.
- Does not add providers, scraping, automatic environment discovery, a
  custom credential vault, microservices, or mandatory LiteLLM.
- Live provider requests require separate owner authorization.

## M10 — Cross-platform reliability and continuous integration

**Status: CI infrastructure implemented; matrix execution pending.** Add
repeatable verification on Windows x64 and Ubuntu Linux for Python 3.11,
3.12, and 3.13. The workflow runs core tests, separate gateway and LiteLLM
integration tests, wheel build, and isolated installed-wheel smoke/full-suite
checks.

**Acceptance criteria**

- GitHub Actions defines all six requested OS/Python combinations with
  `fail-fast: false`; failures and skips remain visible in job output.
- Ruff and the core suite run in every matrix job; gateway and LiteLLM
  integration modules run with their optional extras installed.
- Each job builds a wheel, installs it with optional extras into a fresh
  environment outside the checkout, confirms metadata and import path, runs
  CLI help and the mocked example, checks dependencies, and runs the full
  suite against the installed package.
- Cross-platform tests assert owner-only POSIX profile-file permissions and
  safe SQLite read-only handling of filesystem paths containing URI-special
  characters. Windows ACL semantics remain distinct from POSIX mode bits.
- Documentation separates local evidence, actual CI evidence, unverified
  platforms, and unavailable native credential-store services. No platform
  is called verified until its actual checks pass.

**Current validation boundary**

M10's installed-wheel verification ran locally on Windows x64/Python 3.11.9,
3.12.10, and 3.13.5. Ubuntu is unavailable on the local host (WSL access
denied; Docker daemon unavailable), and the workflow has not run remotely
because this branch has not been pushed. All three Ubuntu matrix entries are
pending actual GitHub Actions results. No live provider calls are part of M10.

## Cross-cutting requirements

- Preserve immutable observation history and rebuildable derived state.
- SQLite is the default durable store; in-memory supports lightweight use and
  tests; Redis remains optional for distributed coordination/state.
- Credentials never enter quota databases.
- Keep provider, framework, proxy, and gateway dependencies outside the domain
  core and optional where appropriate.
- Dashboard scraping remains deferred/experimental unless separately
  approved.
