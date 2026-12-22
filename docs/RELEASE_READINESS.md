# Release readiness remediation

## Scope

This document records the focused remediation for the independent release
readiness audit. No live provider or inference requests were made.

## Corrections

- The standard-library provider transport rejects all redirects. Authenticated
  requests therefore cannot forward bearer headers to either same-origin or
  cross-origin redirect destinations.
- The optional inference gateway always sends the selected candidate's
  `resource` as the outbound model. Caller payload model values cannot silently
  override the routing decision. An unmapped candidate is recorded as
  `adapter_unavailable` and the next ranked candidate may be tried.
- Provider profile credentials and nested JSON settings are defensively
  copied and frozen. Serialization revalidates settings before they are
  exported or persisted.
- SQLite evidence history is ordered by parsed UTC timestamp instant, with
  evidence identity as the deterministic tie-break.
- Quota limits and usage require non-boolean integers. For a zero limit,
  utilization is `0.0` when usage is zero and `None` when usage is positive;
  positive usage still reports its overage.
- The AI agent review brief is explicitly marked as a dated historical
  snapshot and points readers to current state documentation.

## Migration evidence

Schema-v1 migration tests use synthetic databases matching the documented
schema-v1 columns, checks, lookup index, foreign key, and immutability
triggers. They compare IDs, values, timestamps, observation
counts, winner IDs and resolution reasons before and after migration, and
exercise rollback/reopen behavior. They are not captured historical
installation databases. No earlier installed QuotaWeave version with real
quota observations is known to exist; therefore migration from an actual
historical installation remains independently unverified. The project does
not claim real-world legacy migration compatibility.

## Verification record

## Owner-run final Windows verification

The owner ran the final gateway and full suite on Windows 10 with Python
3.13.5, pytest 9.2.0, pytest-asyncio 1.5.0, and httpx:

- `pytest tests/test_gateway.py -vv -s --tb=long --basetemp .venv\pytest-gateway-final`
  — **13 passed in 0.22s**.
- `pytest -q --basetemp .venv\pytest-full-final` — **195 passed, 8 skipped in
  4.38s**. All eight skips were optional LiteLLM integration tests because the
  LiteLLM extra was not installed.

These are owner-run results. In the Codex automation environment, the
gateway test process still stalls at its first async test; a minimal
`asyncio.run(asyncio.sleep(0))` process also stalls. Codex therefore has no
post-fix gateway test result. Codex did run the non-gateway suite with a fresh
basetemp under `.venv`: 182 passed, 8 skipped, with no pytest temp setup
errors.

The pre-fix gateway run had 11 passed and 1 failed. `good` had priority 1
while `missing` used the default priority 100, so `good` ranked first and
`fallback_used=False` matched the original plan. The corrected regression
sets `missing` to priority 0 and `good` to priority 1. `fallback_used` means
that a candidate other than `RoutePlan.selected` succeeded; missing-adapter
attempts remain recorded. An all-candidates-unavailable test verifies every
diagnostic in the exhaustion error.

Codex reran Ruff, `pip check`, and `git diff --check` successfully. A fresh
`pip-audit` scan was not run because the tool is unavailable. No provider or
inference request was made. The canonical PowerShell verifier was syntax-
checked under Windows PowerShell 5.1; the owner supplied the actual final test
results above.

Remediation acceptance tests passed in the owner-run Windows environment.
Synthetic migration tests provide schema-contract evidence only; real
historical installation migration remains unverified and is not claimed.

The generated `.pytest-remediation-release` directory was not removed.
Windows `openfiles` reported local handle tracking is disabled and access is
denied, so the audit could not prove that no process held an open handle. The
directory remains untouched; Git reports an access-denied warning while
scanning it.

## M9 product validation and installed-wheel evidence

The M9 implementation commit
`3bf6486413972a99af452eda5371ea459ce26d14` was packaged as a wheel and
installed into a fresh external Python 3.13.5/Windows x64 environment with
`dev`, `gateway`, and `litellm` extras. The full installed-wheel suite passed:
**212 passed, 0 skipped in 17.38s**. Installed SDK import path, package
metadata, CLI help, mock-only first-use example, Ruff, and `pip check` passed.
The exact wheel hash and command context are in
[compatibility.md](compatibility.md).

This confirms local mocked integration and package behavior only. No live
provider or paid inference request was made. M9 changes have not been
retested on Python 3.11/3.12 or Linux/macOS. Migration from an actual
historical schema-v1 installation remains unverified; synthetic schema
contract tests are not represented as installation evidence. The
`.pytest-remediation-release` directory remains untouched due uncertain
ownership/handles and continues to cause a non-fatal Git/Ruff access warning.
