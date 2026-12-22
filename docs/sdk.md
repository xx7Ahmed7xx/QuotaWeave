# Python SDK

`QuotaWeave` is the shared application facade for Python and the CLI. It takes
explicit profile and storage dependencies; it does not search for configuration
or credentials.

The SDK exposes `QuotaStatus.utilization` as `None` when the limit is zero and
usage is positive, because the ratio is undefined. `remaining` is zero and
`overage` reports the positive excess. API and CLI JSON represent this value as
`null`.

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

## Current scope

The SDK currently has one active provider check adapter (OpenAI project rate
limits), a passive OpenAI response-header evidence adapter, explicit published
policy evidence creation, and generic application/storage ports. Anthropic and
other providers are listed as documented but not yet implemented in the
[capability matrix](provider-capabilities.md). There is no CLI or SDK free-tier
discovery, provider-key validation, HTTP API, routing engine, or live provider
test coverage yet.
