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
