# Python SDK

`QuotaWeave` is the shared application facade for Python and the CLI. It takes
explicit profile and storage dependencies; it does not search for configuration
or credentials.

From the repository root, install the package in the active environment with
`python -m pip install .`. Then run `python examples/first_use.py` for a
complete no-network walkthrough using only a mock transport and mock-only
credential. For development tools, use `python -m pip install -e ".[dev]"`.

The SDK exposes `QuotaStatus.utilization` as `None` when the limit is zero and
usage is positive, because the ratio is undefined. `remaining` is zero and
`overage` reports the positive excess. API and CLI JSON represent this value as
`null`.

Rich passive observations can be submitted through
`QuotaWeave.record_evidence(evidence)`. It validates the evidence and its
measurements, persists it idempotently, and returns `True` only for a new
record. Inserting evidence invalidates the affected assessment. Call
`rebuild_assessments()` explicitly with the desired freshness policy before
reading the updated assessment. Evidence retains its provider, resource,
scope, profile, collection method, provenance, timestamps, confidence, and
measurement dimensions.

## Configure an OpenAI project check

The current OpenAI active endpoint returns configured project/model rate
limits. It requires an organization admin credential; a normal project API key
may not have permission. Set the credential reference using an explicitly
named environment variable or the supported OS credential store:

```python
from pathlib import Path

from quotaweave import ProfileFile, ProviderProfile, QuotaWeave, SQLiteStorage
from quotaweave.profiles import CredentialReference

profiles = ProfileFile(Path.home() / ".config" / "quotaweave" / "profiles.json")
profiles.save(
    profiles.load().put(
        ProviderProfile(
            profile_id="openai-work",
            provider="openai",
            credentials={
                "admin_api_key": CredentialReference(
                    "environment", "OPENAI_ADMIN_KEY"
                )
            },
            scope_type="project",
            scope_id="proj_example",
        )
    )
)

with SQLiteStorage(Path.home() / ".local" / "share" / "quotaweave.sqlite3") as storage:
    quotaweave = QuotaWeave(storage=storage, profile_file=profiles)
    run = quotaweave.check_profile("openai-work")
    print(run.result.state.value, run.result.reason)
    print(f"Saved {run.persisted_count} evidence records")
```

Set `OPENAI_ADMIN_KEY` in the process environment before running the example.
The service resolves that single named reference only for the check; it does
not store the environment value in profile JSON, SQLite, output, or evidence.
For desktop use, `configure_credential(..., value=...)` can store the value in
the OS credential store and write only a reference. Headless deployments can
use explicit environment references.

The returned check result contains configured limits, not live usage or
remaining quota. Evidence is saved by normalized provider, model resource,
and project scope. Assessments are rebuilt under a caller-selected freshness
policy:

```python
from datetime import UTC, datetime, timedelta

quotaweave.rebuild_assessments(
    now=datetime.now(UTC),
    max_age=timedelta(minutes=10),
)
assessment = quotaweave.assessment("openai", "model:gpt-example", "project:proj_example")
```

Because the admin endpoint supplies a configured limit without current usage,
that assessment remains `unknown`. Response-header evidence can provide
per-response usage and reset metadata when a caller or proxy passes those
headers to `OpenAIResponseEvidenceAdapter` and persists the returned evidence.

## In-memory use

For local or test code that does not need restart persistence:

```python
from quotaweave import InMemoryStorage, QuotaWeave

quotaweave = QuotaWeave(storage=InMemoryStorage())
```

The in-memory backend supports the same resolved-status, scoped-evidence, and
assessment service methods, but data lasts only for the process lifetime.

## Current product scope

The SDK currently supports an explicitly configured OpenAI project rate-limit
check (configured limits only), caller-supplied passive OpenAI response-header
evidence, caller-supplied published-policy evidence, local persistence and
assessment, and pure advisory routing over supplied candidates. Rich evidence
can be submitted through `record_evidence`; the local API provides the same
operation at `POST /api/v1/evidence`. The standalone CLI and local HTTP API are
implemented and described in their own guides. Anthropic and other provider
adapters, free-tier discovery, provider-key validation, automatic proxy
observation, and live-provider verification are not implemented or claimed.
