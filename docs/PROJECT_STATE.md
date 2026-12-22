# Project state

## Current branch and milestone

The active M10 branch is `codex/m10-cross-platform`. M0–M9 implementation is
preserved in the branch history, including M9 commits
`3bf6486413972a99af452eda5371ea459ce26d14`; its fresh installed-wheel
acceptance documentation is at `8b2500d537b88b5da6a724c211bbad71bb94e6a4`.
M10 adds a six-combination CI workflow; the first remote CI run remains
pending because this work has not been pushed. Linux is not yet claimed as
verified.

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

## M8 — Production readiness and acceptance complete

The M8 acceptance record below reflects the checks performed at that milestone.
It predates the independent release-readiness audit and is superseded for
current release decisions by the remediation status at the end of this file.

Built `quotaweave-0.1.0-py3-none-any.whl` from the committed source
(SHA-256 `a9d2dee660797885a022f56510fff72b12ce76daf3ee32a61ebc24d84d5cd89f`).
Installed the wheel plus `dev` and `gateway` extras in fresh isolated Python
3.11.9, 3.12.10, and 3.13.5 Windows x64 environments. In each, the complete
suite passed (180 passed, eight LiteLLM optional tests skipped), Ruff passed,
`pip check` passed, installed SDK import resolved to that environment's
`site-packages`, and the installed CLI help succeeded. The test runs were
launched outside the checkout with pytest's source path disabled.

PyPI advisory audits found no known vulnerabilities in resolved gateway/dev,
LiteLLM, keyring, SecretStorage, or their audited dependencies. A first broad
environment audit also flagged old `pip` installer versions in disposable
verification environments; those isolated installers were updated to 26.3.1
and the packaged environment audit then found no known vulnerabilities. This
does not imply that pip is a QuotaWeave runtime dependency. Tests use mock
provider/HTTP behavior; no live inference or provider quota request was made.
Only Windows x64 was tested. Linux/macOS runtime behavior, native credential
store writes (including Windows without an interactive logon session), and
LiteLLM outside Python 3.13/Windows remain documented verification limits.
See [compatibility.md](compatibility.md), [gateway.md](gateway.md), and the
M8 build log.

### Definition-of-done checklist

- [x] SDK, CLI, local API, SQLite persistence/history, provider contracts and
  OpenAI adapters, independent routing, optional LiteLLM plugin, and optional
  OpenAI-compatible gateway are documented and tested.
- [x] Full suites, SQLite recovery/concurrency, API, routing, gateway, and
  mocked provider/integration contracts pass. Packaged Python 3.11–3.13
  matrix, installed imports, CLI, Ruff, and dependency checks pass.
- [x] Clean wheel installation and execution were verified outside the
  checkout on Windows x64.
- [x] Credential-handling, endpoint policy, safe-error, storage, and
  dependency boundaries have been reviewed. Advisory scans found no known
  vulnerabilities in audited project dependency sets; no known critical/high
  defect remains open.
- [x] Documentation records setup, usage, architecture, security boundaries,
  test evidence, and remaining unsupported/unverified capabilities.
- [x] Live providers/inference, non-Windows platforms, platform credential
  store writes, and LiteLLM outside its tested environment are explicitly
  listed as unverified limitations.

## Focused release remediation — owner-run verification passed

On branch `codex/release-remediation` from baseline `d9263d9`, addressed the
audit findings for authenticated HTTP redirects, gateway candidate/model
authority, profile settings mutation, mixed-offset evidence ordering, quota
integer validation, zero-limit utilization, synthetic schema-v1 preservation
assertions, and the stale review brief. The migration fixture remains
explicitly synthetic: migration from a real historical installation has not
been independently verified and is not claimed.

Owner-run verification on Windows 10, Python 3.13.5, pytest 9.2.0,
pytest-asyncio 1.5.0, and httpx: gateway tests — **13 passed in 0.22s**;
complete suite — **195 passed, 8 skipped in 4.38s**. All eight skips were
optional LiteLLM integration tests because the extra was not installed. The
owner used `.venv\pytest-gateway-final` and `.venv\pytest-full-final` as
basetemps. These results are owner-run and are recorded separately from
Codex's checks below.

Codex independently ran the non-gateway suite with a fresh `.venv` basetemp:
182 passed, 8 skipped, with no temp setup errors; Ruff, `pip check`, and diff
check passed. Gateway execution stalls in the Codex automation environment at
the first async test, and a standalone `asyncio.run(asyncio.sleep(0))` probe
also stalls there. The post-fix gateway result above is owner-run, not Codex-
run. The owner's earlier 11 passed, 1 failed run exposed a test ordering
mistake: `good` priority 1 ranked ahead of `missing` at default priority 100.
The regression now explicitly ranks `missing` at 0 and `good` at 1, and
`fallback_used` is defined relative to `plan.selected`.

`pip-audit` is not installed, so no new advisory scan was run. The canonical
PowerShell verifier was syntax-checked but not executed by Codex because its
gateway test stalls in this environment. See
[release readiness](RELEASE_READINESS.md).

The generated `.pytest-remediation-release` directory remains in the
workspace. Windows `openfiles` reports local handle tracking is disabled and
access is denied, so it cannot be proven unused; it was left untouched. Git
also reports an access-denied warning while scanning that directory.

The owner-run gateway and full-suite results satisfy remediation test
acceptance. Real historical schema-v1 installation migration remains an
explicitly documented validation limitation; the synthetic schema-contract
tests are not represented as historical-installation evidence.

## M9 — Product validation (implementation and packaged acceptance complete)

The product promise is explicitly scoped to OpenAI project-configured limits,
caller-supplied OpenAI response-header evidence, local profiles/credential
references/evidence history/assessments, and advisory routing over supplied
candidates. No universal or per-key provider discovery, automatic LiteLLM
ranking, or unsupported provider coverage is claimed.

Implemented in this worktree: `QuotaWeave.record_evidence()` validates rich
evidence and measurement values before idempotent persistence; new records
invalidate the affected assessment until an explicit policy-based rebuild.
`POST /api/v1/evidence` uses the same facade and preserves existing 64 KiB,
loopback, optional bearer-auth, and safe-error behavior. Passive OpenAI
response evidence can carry caller-supplied profile/scope and safe provenance.
OpenAI admin configured batch-token/day and requests/day fields now retain
their documented 86,400-second windows. Common credential-shaped evidence
identifiers, provenance and measurement metadata are rejected using
conservative domain shape checks.

The runnable `examples/first_use.py` uses an in-memory mock credential and
mock transport only. It persists configured-limit evidence and response-header
evidence, rebuilds assessments, and shows configured-limit `unknown`, recent
`available`, and stale states. A test executes the example.

Source verification on Python 3.13.5: full suite **204 passed, 8 skipped in
5.84s**. The eight skips are optional LiteLLM tests; they are not counted as
passing. Loopback API tests initially received WinError 10013 in the restricted
process, then passed when run with local loopback permission. Ruff passed,
`pip check` found no broken requirements, and `git diff --check` returned
success (Git emits the pre-existing access-denied warning while scanning the
untouched `.pytest-remediation-release` directory). No live provider or
inference request was made.

The wheel built from M9 commit `3bf6486413972a99af452eda5371ea459ce26d14`
was installed into a fresh isolated Python 3.13.5 environment outside the
checkout, with `dev`, `gateway`, and `litellm` extras from official PyPI. The
wheel SHA-256 is
`b914baf80a531ffd93d3d8d8ca20ffe4c7df6e9eb55b79c858e0ac299fdc94b2`.
The installed import resolved to that environment's `site-packages`; package
metadata and all three extras were present; installed CLI `--help`, the
mocked first-use example, Ruff, and `pip check` succeeded. The full suite ran
from outside the checkout with pytest's `pythonpath` disabled: **212 passed,
0 skipped in 17.38s**, including the LiteLLM integration tests with the
optional extra installed. Ruff printed an access-denied warning while
scanning the pre-existing `.pytest-remediation-release` directory, then
reported all checks passed. That directory was not modified or removed.

This is installed-wheel verification on Windows x64/Python 3.13.5 only. M3's
Python 3.11–3.13 matrix predates M9 changes; M9 itself has not been rerun on
Python 3.11/3.12 or Linux/macOS. No live provider or inference request was
made. The actual historical schema-v1 migration limitation remains unchanged.
See [compatibility.md](compatibility.md) for exact package evidence.

## M10 — Cross-platform reliability and continuous integration

**CI infrastructure implemented; matrix execution pending.** Added a
GitHub Actions matrix for Windows and Ubuntu with Python 3.11, 3.12, and
3.13; source core tests, targeted gateway and LiteLLM tests, wheel build, and
fresh external wheel installation/full-suite smoke verification. Added
`scripts/verify-installed-wheel.py` to assert installed import location,
metadata/extras, CLI, mock example, Ruff, `pip check`, and the complete suite.

Fresh installed-wheel evidence is Windows x64 on Python 3.11.9, 3.12.10,
and 3.13.5: **213 passed, 1 skipped** on each; the only skip is the expected
POSIX-only permissions test. The Python 3.13.5 source suite was **205 passed,
9 skipped** (eight optional LiteLLM tests absent from the project environment
and the POSIX-only permissions test). Targeted gateway tests: **13 passed**;
LiteLLM tests: **8 passed** on Python 3.13.5. Ubuntu CI has not run. The
three-version working-tree wheel run used hash `e250…`. The committed
wheel from `89a208e243910c94e4b0c6bd3beea66e0fdd08c8` has SHA-256
`b3e4f2b27d53063981b75bed350f9f4fe11e10d7b7072a994eb0dc2ba64a8ed7` and
passed the same installed-wheel suite on Python 3.13.5. Details are in
[compatibility.md](compatibility.md).

The local host cannot execute Linux: WSL returned `E_ACCESSDENIED` and Docker
has no running daemon. The workflow is not remotely verified because M10 has
not been pushed. Ubuntu M10 combinations therefore remain unverified; no CI
pass is claimed. Native desktop credential stores are
mocked in tests and require platform services for real use. See
[compatibility.md](compatibility.md).
