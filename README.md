# QuotaWeave

Provider-independent infrastructure intelligence for API and AI capacity.

## Project status

M0–M8 are complete and M9 product validation is in progress. QuotaWeave is
currently a focused Python SDK and local CLI/API foundation with one active
provider check (OpenAI project-configured limits), passive OpenAI response-
header evidence, local history, and advisory routing. It is not a universal
provider or per-key quota discovery tool.

## Design principles

- Python-first implementation.
- Apache License 2.0.
- Independent of LiteLLM.
- Provider-reported facts separated from estimates.
- Optional infrastructure stays outside the core runtime dependency set.
- SQLite for durable local persistence.
- In-memory mode for lightweight deployments.

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest -v
```

## Current implementation

The initial prototype provides:

- Provider-independent quota status models.
- Observation source and confidence metadata.
- An in-memory reference backend behind the `QuotaStorage` protocol.
- A SQLite backend with persistent observation history and resolved statuses.
- A transport-independent OpenAI response-header adapter for request and token rate limits.
- Provider-independent evidence, multi-dimensional measurements, freshness and assessment values.
- SQLite schema v2 with immutable scoped evidence/measurements, persisted derived assessments, and an additive v1 history migration.
- Passive OpenAI response-header evidence and an explicit OpenAI admin rate-limit check client; admin results are configured limits, not live use.
- Explicit published-policy evidence creation that performs no scraping and is not treated as live quota.
- CLI commands for read-only resolved-status/history inspection, explicit provider checks, profile/credential management, evidence and assessment inspection, rebuilds, and local API serving.
- Versioned non-secret provider profiles and explicit credential references stored separately from quota data.
- A minimal quota state engine with explicit save outcomes.

### Observation reconciliation

Storage keeps one resolved current status per normalized provider/resource pair.
Source authority is ordered `provider_reported` > `observed` > `estimated` >
`unknown`. Higher authority wins even when its timestamp is older. At equal
authority, newer timestamps win; at equal timestamps, higher confidence wins.
If authority, timestamp, and confidence all tie, a stable lexical comparison
of unit, limit, usage, and reset time selects the winner. Identical ranked
observations leave the current status unchanged. `record` returns an explicit
accepted, retained, or unchanged result with a reason, so callers can see why
an observation did not become current. When sources disagree, the more
authoritative source remains current.

### SQLite storage

`SQLiteStorage(path)` implements `QuotaStorage` and the observation history
extension. It accepts a filesystem path or `":memory:"`, creates its schema
when needed, and should be closed with `close()` or a `with` block. Every valid
submission is retained in immutable history, including older and lower
authority observations. `list_observations(provider, resource)` reads history;
`get` and `list_all` return only resolved current statuses. A content-derived
SHA-256 identity makes exact submissions idempotent; equivalent timestamps
expressed with different UTC offsets share an identity. Duplicate submissions
do not create another history row.

Schema version 2 retains v1 `schema_info`, `observations`, and `resolved_statuses`,
and adds immutable `evidence_records` and `measurements`. Migration preserves
v1 observation IDs and backfills them as `legacy-unscoped` evidence. Saves atomically insert history and
update the resolved pointer. `rebuild()` recalculates all resolved pointers
from history using the same reconciliation code. `get_resolution_reason()`
reports why the winning observation became current. The richer evidence API
uses `save_evidence()` and `list_evidence(provider, resource, scope_id)`;
`rebuild_assessments(now, max_age, limited_at_or_below)` derives a separate
scoped projection. New evidence invalidates the affected projection until it
is explicitly rebuilt with a freshness policy.

Reconciliation does not yet apply freshness-based authority changes. The
Phase 2A authority ordering is fixed until a future policy revision.

Provider and resource identifiers are stripped and case-folded when a status
is created and when storage is queried. Limits and usage are preserved as
reported, including valid usage above the limit; `remaining` and `overage`
report the non-negative portions separately. Quota counts must be non-boolean
integers. Utilization is a ratio for a positive limit; for a zero limit it is
`0.0` when usage is zero and `null` (undefined) when usage is positive.
Timestamps require a usable UTC offset.

Additional provider adapters and persistence enhancements such as optional
Redis support are planned for later phases. SQLite persistence and the
LiteLLM candidate-filter plugin are implemented. The gateway is separate and
optional; it is not part of core routing or the local API.

### Command line

After installing the project, use `quotaweave --database PATH list` to list
resolved statuses, `show --provider NAME --resource NAME` to inspect one, and
`history --provider NAME --resource NAME` to view retained observations. The
CLI opens an existing schema-version-1 or schema-version-2 database in SQLite read-only mode; it
does not create, migrate, or update database files. See [CLI usage](docs/cli.md).

Profile and credential-management commands use explicit configuration and
credential references; `check` performs the supported OpenAI project check.
See [provider profiles](docs/profiles.md).

See the [provider capability matrix](docs/provider-capabilities.md) for the
distinction between implemented parsers, documented but unsupported endpoints,
and evidence that is not live remaining quota.

The current first-use workflows are documented in the
[Python SDK guide](docs/sdk.md) and [CLI guide](docs/cli.md). An OpenAI check
requires an explicit project profile and organization admin credential; the
endpoint returns configured limits, not live used/remaining quota.

See the [Python compatibility and packaged-install matrix](docs/compatibility.md)
for verified wheel installation results under Python 3.11, 3.12, and 3.13.
The local HTTP API is documented in [docs/api.md](docs/api.md).
The advisory, non-executing route planner is documented in [docs/routing.md](docs/routing.md).
The optional LiteLLM candidate-filter integration and tested version are documented in [docs/litellm-bridge.md](docs/litellm-bridge.md).
From the project checkout, install it only when needed with
`python -m pip install -e ".[litellm]"`.
The separate OpenAI-compatible inference gateway is documented in
[docs/gateway.md](docs/gateway.md). Install it only when needed with
`python -m pip install -e ".[gateway]"` from the project checkout.

For a complete no-network first-use walkthrough, install the project and run
[`examples/first_use.py`](examples/first_use.py). It uses a mock transport and
mock-only credential, then shows configured-limit `unknown`, recent response
evidence, and stale evidence separately.

```powershell
python -m pip install .
python examples/first_use.py
```

## License

Apache License 2.0. See the LICENSE file before public distribution.
