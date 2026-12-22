# Build log

## M0 — Approved architecture and domain alignment

- Reconciled the earlier library-only charter and roadmap to the owner-approved
  product: SDK and local service/API, profiles and credentials, provider
  intelligence, independent router, optional proxy integrations, and later
  optional gateway.
- Recorded decisions for SDK/service parity, distinct evidence/measurement/
  observation/freshness/assessment/routing concepts, credential boundaries,
  LiteLLM ownership, and router/gateway separation.
- Replaced the vague later-phase list with M0–M8 and testable acceptance
  criteria. Updated AGENTS and workflow commit guidance to match the mandate.
- Added `docs/MIGRATION_ASSESSMENT.md`. It inventories current `QuotaStatus`
  and SQLite v1 limitations and recommends preserving v1 rows/IDs, transactional
  additive migration, explicit legacy-unscoped mapping, and ambiguity-safe
  compatibility. No domain code or SQLite schema was changed in M0.
- Preserved all pre-existing uncommitted documentation by incorporating and
  aligning it; no files were reset or discarded.
- Verification: `pytest -q` — 66 passed; Ruff — all checks passed;
  `git diff --check` — passed. No product code or database migration was run.

## M1 — Profiles and credential management

- Added version-1 JSON provider profiles with provider/scope metadata and
  credential references only. Profile writes are atomic; Unix file mode is
  owner-only. Unknown schema fields and credential-looking settings are
  rejected.
- Added `SystemCredentialStore` via `keyring>=25.7,<26`, with a Linux
  `secretstorage` dependency marker. It allows only Windows native Credential
  Locker, macOS Keychain, and Linux SecretService backend module identities;
  all other backends fail closed. Environment references support headless
  deployment injection.
- Added CLI profile add/list/remove and credential set/remove. Direct values
  use a double hidden terminal prompt; explicit one-variable `.env` import
  stores into the selected OS backend without modifying or printing the value.
- No provider checks, key validation, profile discovery, SQLite changes, or
  LiteLLM runtime integration are included in M1.
- Full suite: 90 passed; Ruff clean; `pip check` clean. Editable installation
  refreshed and installed CLI profile help ran. A temporary
  profile plus environment-reference CLI smoke test succeeded.
- Platform limitation: this Windows automation session selected the native
  backend but a real write failed with WinError 1312 (no interactive logon
  session). Store behavior is unit-tested with an isolated fake backend;
  native credential write needs verification from an ordinary user session.
  macOS and Linux native backends were not available for live tests.

## Phase 2C — Autonomous Development Foundation

- Inspected Git state: branch `main`, baseline commit `fb02032`; Phase 2A/2B changes were uncommitted and preserved.
- Independently ran `.\.venv\Scripts\python.exe -m pytest -q`: 40 passed.
- Independently ran `.\.venv\Scripts\python.exe -m ruff check .`: all checks passed.
- Confirmed existing `LICENSE` identified itself as abbreviated, then replaced it with the complete Apache License 2.0 terms and appendix.
- Added agent procedures, project docs, a health-check script, and a guarded OpenCode worktree setup script.
- Did not create a worktree or commit. Worktree creation is blocked by the deliberately dirty source tree until the owner prepares a clean base.

## Workflow revision

- Replaced the permanent OpenCode worktree model with one permanent project directory and optional sequential OpenCode review/development.
- Temporary branch/worktree use is reserved for genuine parallel implementation with explicit ownership and integration checks.
- Removed the old `opencode/phase3` worktree registration while preserving its branch. The empty directory could not be removed because Windows reported it was in use by running OpenCode processes; no process was terminated.
- `.\scripts\health-check.ps1`: Python 3.13.5, 40 tests passed, Ruff clean.
- `git diff --check`: passed; only Git line-ending conversion warnings were reported.

## Phase 3 — Provider adapter boundary

- Added a transport-independent adapter protocol with normalized result and error types.
- Added an OpenAI rate-limit response-header adapter for requests, tokens, and project token dimensions. It performs no network calls and handles no credentials or retries.
- Added synthetic tests for parsing, case-insensitive header names, reset durations, missing/partial/malformed data, over-limit values, and persistence integration.
- Added `examples/openai_rate_limits.py` and adapter documentation.
- Full pytest suite: 56 passed. Ruff: all checks passed. Synthetic example executed successfully.
- Live OpenAI integration was not attempted; the adapter requires caller-supplied response headers.

## Phase 4 — Read-only command line

- Added `quotaweave list`, `show`, and `history` commands with JSON output and a `python -m quotaweave` entry point.
- Added SQLite `read_only=True` mode using SQLite URI `mode=ro`; read-only access rejects missing or unsupported databases and blocks saves/rebuilds.
- Added CLI tests for each command, missing data/database, and read-only immutability; added storage concurrency and history immutability tests.
- Full pytest suite: 65 passed. Ruff: all checks passed. Installed editable entry point was exercised against a temporary database.
- No HTTP API, network request, provider credentials, or runtime dependency was added.

## Phase 5 — Project acceptance

- Added an end-to-end test that parses mocked OpenAI rate-limit headers, persists the resulting observation, and verifies it through the read-only CLI.
- Built and installed the wheel in a temporary clean Python 3.13.5 virtual environment; verified imports for the package, SQLite backend, and adapter, then ran the installed `quotaweave --help` entry point. The temporary environment was removed afterward.
- Full pytest suite: 66 passed. Ruff: all checks passed. `git diff --check`: passed.
- No project configuration file or credentials are required or consumed by current functionality; live provider transport and authentication are intentionally caller-owned and unverified.

## LiteLLM bridge design note

- Documented a proposed LiteLLM bridge boundary, deployment identity, quota-scope distinction, credential handling, data flow, routing/logging direction, and unresolved design questions in `docs/litellm-bridge.md`.
- Linked the proposal from architecture, charter, roadmap, and README; recorded D-010 explicitly as a proposal, not implementation approval.
- No credential/configuration reader or bridge code was added. No `.env` or secret values were inspected.
- Pytest: 66 passed. Ruff: all checks passed. `git diff --check`: passed.
- Refined the proposal to include explicit provider profiles (proposed versioned JSON metadata), pluggable credential stores, active versus passive provider quota signals, and explicit unsupported/unknown outcomes when a provider exposes no accessible quota data.
- Added source and confidence distinctions for live endpoint data, dashboard/public documentation, observed usage, and estimated usage; documented freshness, provider-change maintenance, and bounded retry/error-state handling.

## M2 — Provider intelligence foundation (complete)

- Added provider-independent evidence kinds, collection methods, optional typed
  measurements, freshness evaluation, and assessment value types. Missing
  measurements remain absent; domain code does not infer live remaining quota.
- Refined the migration target before code changes. SQLite schema v2 is
  additive, keeps schema-v1 tables and observation IDs, backfills legacy rows
  as `legacy-unscoped` evidence with `legacy_unknown` method, and adds
  immutable scoped evidence/measurement history with explicit-scope queries.
- Added an active-check parsing port, typed outcomes, bounded retry-delay
  policy, and a mocked parser for documented OpenAI project configured rate
  limits. This endpoint reports configuration, not live remaining/usage. No
  credentials were accessed and no live requests were made.
- Added a passive evidence adapter around the compatible OpenAI response
  header parser. It requires explicit profile/scope context.
- Added an explicit OpenAI project rate-limit client using stdlib HTTP,
  bounded body/timeout, injected test transport, secret-free typed failures,
  and bounded retries. The raw credential is supplied only for the call; no
  live request was made.
- Added deterministic assessment selection and interpretation. It ranks
  evidence separately from the legacy status reconciliation policy, applies
  freshness after authority selection, and leaves limit-only observations
  unknown.
- Added a persisted scoped assessment projection with explicit freshness
  policy, evidence references, reason, and assessment time. New evidence
  invalidates only its scoped projection; an explicit transactional rebuild
  reconstructs projections from immutable history.
- Added HTTP error normalization for auth, missing endpoint, throttling,
  service outage, and other client errors, including bounded parsing of
  `Retry-After` seconds/date values.
- Added `docs/provider-capabilities.md` to distinguish implemented parsers,
  documented sources awaiting adapters, and source limitations. Anthropic is
  currently documented as an unimplemented source; no extra provider support
  is claimed.
- Final M2 verification: Python 3.13.5, pytest 140 passed, Ruff clean,
  `git diff --check` passed, `pip check` clean, imports passed, and
  `scripts/health-check.ps1` passed. All provider checks use fake transports;
  no live provider request or credential was used.
- M2 acceptance is complete. Profile-driven SDK orchestration is M3 scope;
  Anthropic is documented but has no adapter, and unsupported provider
  surfaces remain explicit in the capability matrix.

## M3 — Python SDK and standalone CLI (in progress)

- Added `QuotaWeave` as a shared application facade for explicit profile and
  credential-reference management, provider checks, legacy status operations,
  scoped evidence/history, and assessment rebuilds.
- Added active OpenAI check orchestration from a project profile's
  `admin_api_key` reference. Successful evidence is persisted; missing
  credentials and unsupported providers return typed safe outcomes.
- Extended `InMemoryStorage` to retain scoped evidence and rebuild assessments.
- Routed existing CLI status/profile/credential operations through the service
  and added `check`, `evidence`, `assessment`, and `rebuild-assessments`.
- Added SDK and updated CLI/profile documentation. M3 tests currently pass
  along with the full suite; final clean-install and interface acceptance
  verification remains pending.
- Current verification: pytest 145 passed, Ruff clean, diff check passed,
  dependency check clean, public SDK import succeeded, and the installed
  editable CLI help lists all new commands. No live provider request was made.
- Follow-up: preserved case in opaque scope identifiers while continuing to
  normalize provider/resource identifiers, documented as D-017, and added
  SQLite/in-memory isolation tests for case-distinct scopes. Updated stale
  roadmap and architecture descriptions. Final pytest: 147 passed; Ruff and
  `git diff --check` passed. `pip check` was clean; SDK import and CLI help
  succeeded. A fresh wheel/install attempt in a temporary directory was
  blocked because outbound PyPI access is unavailable. Follow-up local
  inspection found setuptools 80.9.0 in global Python 3.13.5 and 82.0.1 in
  pgAdmin Python 3.13.12, but no standalone `wheel` distribution in those or
  the project venv; the pgAdmin interpreter exposes only setuptools' vendored
  wheel module. No compatible wheel package was found in the inspected pip
  cache or common local wheelhouses. That blocker was resolved in final M3
  verification below; no build requirement was changed.

## M3 — Python SDK and standalone CLI (complete)

- Built `quotaweave-0.1.0-py3-none-any.whl` in a fresh Python 3.13.5 build
  environment using the unchanged `setuptools>=68` and `wheel` requirements;
  installed setuptools 84.2.1 and wheel 0.48.0 from official PyPI. The wheel
  SHA-256 is recorded in `docs/compatibility.md`.
- Downloaded official Python 3.11.9 and 3.12.10 Windows x64 artifacts from
  python.org. The signed installers could not initialize the missing Windows
  shell-folder mapping in this automation session, so the complete official
  release ZIP distributions were extracted under the temporary verification
  root. No existing Python installation, PATH, or launcher was changed.
- Installed the built wheel in separate fresh isolated environments for
  Python 3.11.9, 3.12.10, and 3.13.5. In every environment, the full suite
  passed (147 tests), SDK import resolved from the venv `site-packages`, the
  installed CLI help passed, package metadata was present, `pip check` found
  no broken requirements, and Ruff passed.
- The default pytest temp location returned `WinError 5`; the full suite was
  rerun without deselection using a fresh explicit `--basetemp` per
  environment. No live provider requests were made.
- Compatibility evidence and platform/version limits are recorded in
  `docs/compatibility.md`. Wheel install was tested on Windows x64 only.

## M4 — Local service and HTTP API (complete)

- Added a standard-library `LocalAPIServer` over the shared application
  service, API v1 health/profile/check/status/history/evidence/assessment
  endpoints, JSON error contracts, 64 KiB body limit, and explicit lifecycle.
- The server defaults to IPv4 loopback and rejects all non-loopback binds
  because this built-in server does not provide TLS. Optional bearer auth is
  supplied by the name of an environment variable, never a CLI token value.
- Made `SQLiteStorage` serialize public operations across threads so threaded
  API handlers cannot interleave operations on one connection; added a shared
  connection concurrency test.
- Initial API tests exposed the sandbox's loopback socket restriction and
  inaccessible default pytest temp path. A dedicated `--basetemp` and the
  authorized local-network test execution were used for contract tests.
- Final verification: pytest 155 passed; Ruff passed; `pip check` found no
  broken requirements; `git diff --check` passed. The full suite ran with an
  explicit fresh pytest base directory and authorized loopback access. No
  external provider request was made. No web framework or runtime dependency
  was added.

## M5 — Independent routing (complete)

- Added a pure route planner with immutable candidates, constraints, per-candidate evaluations, stable ranked alternatives, and deterministic rejection explanations. Supported preferences are priority, cost, and locality; unknown availability requires explicit opt-in, while stale and failure states remain ineligible.
- Plan evaluations preserve candidate evidence/scope references and freshness labels. Plans remain advisory and do not reserve quota or execute requests.
- Verification: full pytest suite — 164 passed; Ruff passed; `pip check` found no broken requirements; `git diff --check` passed. Existing HTTP tests ran with authorized loopback access. No live provider calls were made.

## M6 — Provider-independent routing integration and LiteLLM plugin (complete)

- Added `RoutingIntegration`, `IntegrationCandidate`, and `IntegrationDecision` in core. The contract carries opaque host IDs, optional M5 route signals, ranked plans, retained/excluded IDs, explanation, and fail-open state.
- Added an optional `litellm` extra constrained to `>=1.114.2,<1.115`. The isolated environment used official PyPI LiteLLM 1.114.2 with Python 3.13.5. The adapter implements the documented async routing plugin contract against the package's actual `RoutingContext` and was accepted by `litellm.Router(plugins=[...])`.
- The plugin filters explicit quota exhaustion and configured hard constraints, publishes ranked candidate/evidence/scope/freshness explanations in `context.signals`, and leaves native LiteLLM selection, health/cooldown, request execution, retries, and fallbacks intact. Unknown, stale, failed, unsupported, and unmapped candidates remain. An all-exhausted pool fails open to native host policy. No inference request was sent.
- Full suite with optional extra: 178 passed. Core-only suite: 170 passed, eight optional tests skipped. Ruff passed in both environments; `pip check` and `git diff --check` passed. Optional LiteLLM integration coverage is verified on Python 3.13.5/Windows x64; 3.11/3.12 and non-Windows integration environments remain unverified.
- No LiteLLM runtime dependency was added to core. M7 inference gateway, custom-strategy selection, other proxy adapters, and proxy YAML deployment coverage remain deferred.

## M7 — Optional inference gateway (implementation complete)

- Added `quotaweave[gateway]`, keeping `httpx` optional and out of the core runtime requirements. The `OpenAICompatibleAdapter` supports chat completions and byte streaming; HTTPS is required remotely and HTTP is limited to loopback. Callers supply credentials directly; QuotaWeave does not persist or resolve them.
- Added `QuotaWeaveGateway` over existing M5 route plans with request/response transforms, bounded transient retries, ranked fallback, safe attempt reporting, stream cancellation, and a no-replay rule after stream output begins.
- Installed `.[dev,gateway]` in an isolated Python 3.13.5 environment from official PyPI. Gateway contract tests: 10 passed. Full optional-gateway suite: 180 passed, eight LiteLLM integration tests skipped because the LiteLLM extra was absent. Ruff and `pip check` passed.
- The core-only `.venv` suite passed: 170 passed, nine skipped (one gateway module, eight LiteLLM cases). Ruff passed. Its first run had five loopback API failures under the sandbox; rerunning the full suite with the authorized loopback permission and a fresh repo-local pytest base passed.
- Mock HTTP transports were used; no live inference request was made. Gateway behavior is verified only on Python 3.13.5/Windows x64. Provider-specific protocols and execution adapters remain unimplemented.

## M8 — Production readiness and full acceptance (complete with documented limits)

- Built the committed M7 source as `quotaweave-0.1.0-py3-none-any.whl` with Python 3.13.5, setuptools 84.2.1, and wheel 0.48.0. SHA-256: `a9d2dee660797885a022f56510fff72b12ce76daf3ee32a61ebc24d84d5cd89f`.
- Installed the wheel with `dev` and `gateway` extras into clean environments for Python 3.11.9, 3.12.10, and 3.13.5. Each full suite ran from outside the checkout with `pythonpath` overridden: 180 passed, eight LiteLLM integration tests skipped. Each environment also passed Ruff, `pip check`, SDK import-path verification from installed `site-packages`, and installed CLI `--help`.
- PyPI advisory audits reported no known vulnerabilities for the resolved gateway/dev, LiteLLM 1.114.2, keyring, SecretStorage, and audited transitive packages. The first broad site-packages scan also found advisories for the disposable environments' pip installers. Upgraded those M8 test-environment installers to pip 26.3.1; the follow-up installed-environment audit reported no known vulnerabilities. Pip is not declared as an application runtime dependency.
- Existing SQLite restart/history/rollback/concurrency tests, provider adapter contract tests, API tests, routing tests, optional LiteLLM contract tests (on Python 3.13.5/Windows x64), and gateway tests passed. All external/provider behavior was mocked. No live inference or provider quota requests were made.
- Remaining limits: tests and wheel installation are Windows x64 only; LiteLLM is verified only on Python 3.13.5/Windows x64; macOS/Linux behavior, native credential-store writes (Windows could not write without an interactive logon session), and live providers are unverified. These limits are documented in `docs/compatibility.md` and `docs/PROJECT_STATE.md`.

## Focused release-remediation audit follow-up

- Created `codex/release-remediation` from clean `main` at `d9263d9`; no
  commit has been created.
- Disabled all HTTP redirects in the bearer-capable urllib transport, added
  same-origin and cross-origin redirect regression cases using dummy values,
  made the selected route candidate's resource authoritative for gateway
  outbound model requests, froze profile mappings and revalidated them during
  export, sorted SQLite evidence by parsed UTC instant, enforced non-boolean
  integer quota counts, and defined positive usage with zero limit as
  undefined utilization.
- Strengthened synthetic schema-v1 tests to compare pre/post IDs, complete row
  values and timestamps, observations, resolved winners, and reasons. The
  fixture is explicitly not from a real installation. Real historical
  installation migration remains independently unverified.
- Marked `AI_AGENT_REVIEW_BRIEF.md` as an archived 2026-12-21 snapshot and
  added `docs/RELEASE_READINESS.md`.
- Codex Python 3.13.5: focused tests — 93 passed, plus API/CLI JSON-null
  checks — 2 passed. The non-gateway suite with a fresh `.venv` basetemp
  passed: 182 passed, 8 skipped (optional LiteLLM tests). Ruff, `pip check`,
  and `git diff --check` passed. API loopback tests passed.
- In the Codex automation environment, a gateway run stalled at its first
  async test, and a minimal `asyncio.run(asyncio.sleep(0))` also stalled.
  These are not recorded as test failures or passes. `pip-audit` is not
  installed, so no fresh advisory scan was run. No live provider/inference
  request was made.
- Added `scripts/verify-release-remediation.ps1` with a timestamped start
  banner, environment/extra checks, gateway-then-full-suite order, Ruff,
  `pip check`, diff validation, and conservative pytest-temp handling. Its
  syntax parsed successfully with Windows PowerShell 5.1; it was not executed
  because this environment cannot advance `asyncio.run`.
- `.pytest-remediation-release` was investigated. No process command line
  matched its path, but Windows `openfiles` reported local handle tracking is
  disabled and access is denied. Because no open-handle check was possible,
  the directory was not removed. Git reports an access-denied warning while
  scanning it.
- The owner reported a pre-fix gateway run of 11 passed, 1 failed because
  `missing` had default priority 100 while `good` had priority 1. The planner
  therefore selected `good` first, making `fallback_used=False` correct for
  that input. The regression now explicitly assigns `missing` priority 0 and
  `good` priority 1. `fallback_used` is now defined by whether the successful
  candidate differs from `plan.selected`; missing-adapter attempts remain
  recorded as `adapter_unavailable`. Added coverage for all candidates lacking
  adapters and preservation of every diagnostic in the exhaustion error.
- The owner verified on Windows 10 with Python 3.13.5, pytest 9.2.0,
  pytest-asyncio 1.5.0, and httpx: `pytest tests/test_gateway.py -vv -s
  --tb=long --basetemp .venv\pytest-gateway-final` — **13 passed in 0.22s**;
  `pytest -q --basetemp .venv\pytest-full-final` — **195 passed, 8 skipped
  in 4.38s**. All eight skips were optional LiteLLM integration tests because
  the LiteLLM extra was not installed. These are explicitly owner-run results;
  Codex's automation environment still cannot complete the async tests.
- The owner-run full suite used fresh `.venv` basetemps and did not report the
  prior `%TEMP%\pytest-of-...` permission errors. The old
  `.pytest-remediation-release` directory remains untouched because current
  process ownership/open-handle checks could not prove it safe to remove.
- The canonical verifier retains unique `.venv` basetemps, the start banner,
  package checks, ordered gateway/full-suite runs, Ruff, `pip check`, diff
  check, and conservative temp handling. The two redundant `-ps51` script
  variants were inspected and removed; the v2-only temporary version probe
  was unnecessary because the canonical script performs that check inline.

## M9 — Product validation and end-to-end evidence flow

**Status: complete within the documented limits below.**

- Established the narrow initial product promise: OpenAI project-configured
  limits, caller-supplied OpenAI response-header evidence, local evidence and
  assessments, and advisory routing from supplied candidate data. Removed
  outdated README/SDK statements that denied implemented CLI/API/routing
  functionality and clarified that configured limits are not live use.
- Added validated, idempotent `QuotaWeave.record_evidence()` and
  `POST /api/v1/evidence`. API ingestion reuses the existing application
  boundary, 64 KiB body cap, loopback bind, optional bearer auth and
  redacted-error contract. New evidence invalidates the scoped assessment;
  callers explicitly rebuild with a freshness policy.
- The passive OpenAI evidence adapter now accepts optional caller-supplied
  safe provenance and preserves profile, scope and timestamp. Domain evidence
  rejects common credential-shaped values in identifiers, provenance, and
  measurement metadata.
- Official OpenAI project-rate-limit docs specify batch input tokens per day
  and requests per day. Both are represented with `window_seconds=86400`;
  one-minute fields use 60. These are configured limits only. Added parser
  regressions for both daily fields.
- Added a complete mock-only `examples/first_use.py` and a test that executes
  it. The workflow creates explicit profile metadata, mocks an admin check,
  parses and ingests response headers, persists and rebuilds evidence, and
  demonstrates configured-limit unknown, recent available, and stale state.
- Full source suite on Python 3.13.5: **204 passed, 8 skipped in 5.84s**. The
  skips are the optional LiteLLM plugin tests (not passing tests). API tests
  required authorized loopback access; they passed in the complete run. Ruff
  passed, `pip check` found no broken requirements, and `git diff --check`
  returned success with the known warning for the untouched pytest temp
  directory. No external provider or inference calls were made.
- Built M9 implementation commit
  `3bf6486413972a99af452eda5371ea459ce26d14` as
  `quotaweave-0.1.0-py3-none-any.whl`; SHA-256
  `b914baf80a531ffd93d3d8d8ca20ffe4c7df6e9eb55b79c858e0ac299fdc94b2`.
- Installed the exact wheel in a fresh external Python 3.13.5 environment
  with `dev`, `gateway`, and `litellm` extras from official PyPI. Installed
  import path was the external `site-packages`; package version and declared
  extras were verified. CLI help and the mock-only first-use example passed.
- Full tests ran from outside the checkout with pytest `pythonpath` empty:
  **212 passed, 0 skipped in 17.38s**. LiteLLM 1.114.2 and gateway httpx
  0.29.0 were present, so optional integration tests ran. Ruff 0.17.8
  reported all checks passed; `pip check` found no broken requirements.
- Ruff emitted an access-denied warning while scanning the pre-existing
  `.pytest-remediation-release` directory. It was left untouched. No live
  provider/inference request was made. M9 wheel verification is limited to
  Windows x64/Python 3.13.5; real historical schema-v1 migration remains
  unverified. See [compatibility.md](compatibility.md).

## M10 — Cross-platform reliability and continuous integration

- Added `.github/workflows/ci.yml` for Windows x64 and Ubuntu Linux with
  Python 3.11, 3.12, and 3.13. Every job runs Ruff and core tests, then
  gateway and LiteLLM tests with their extras, builds a wheel, and invokes
  `scripts/verify-installed-wheel.py` for fresh outside-checkout install,
  metadata/import checks, CLI, mocked example, dependency check, Ruff, and
  full installed-wheel suite. The workflow has not been pushed or run by
  GitHub Actions; its six results remain pending.
- Added cross-platform SQLite read-only path coverage using spaces and `#`,
  and a POSIX-only profile JSON owner-mode check. Existing credential tests
  still mock OS-native stores; no credential-store architecture was changed.
- Windows x64/Python 3.13.5 local source run: **205 passed, 9 skipped**
  (eight LiteLLM tests absent from project `.venv`, one intentional POSIX
  test skip). Fresh external wheel environment, all extras: **213 passed,
  1 skipped** (POSIX-only test). Gateway: **13 passed**; LiteLLM 1.114.2:
  **8 passed**. Ruff, `pip check`, installed SDK path, CLI help, and mocked
  example passed.
- Wheel built with Python 3.13.5 and isolated declared build requirements;
  SHA-256 `e250d98a72ced3db53f1e68215208ddfa74d2e684066cffd7bfb1efa89840f9c`.
- The working-tree wheel above passed on Python 3.11.9, 3.12.10, and 3.13.5.
  Rebuilt after commit `89a208e243910c94e4b0c6bd3beea66e0fdd08c8`; the exact
  committed wheel hash was
  `b3e4f2b27d53063981b75bed350f9f4fe11e10d7b7072a994eb0dc2ba64a8ed7` and
  its Python 3.13.5 fresh-wheel run also passed 213 tests with one expected
  POSIX-only skip. The different hashes are recorded separately; 3.11/3.12
  are not attributed to the committed wheel bytes.
- Ubuntu execution is not available locally: WSL returned access denied and
  Docker's engine pipe/daemon is unavailable. The first GitHub Actions run is
  required before claiming Ubuntu CI verification. All three Ubuntu M10
  combinations and native OS credential-store use remain unverified. No live
  provider calls were made. `.pytest-remediation-release` remains untouched.
