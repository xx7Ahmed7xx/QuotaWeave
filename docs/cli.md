# Command-line interface

The `quotaweave` executable is installed by the project entry point.
`list`, `show`, and `history` require an existing SQLite database and open it
read-only. Profile/credential commands use an explicitly selected JSON config
file and do not require a database.

```powershell
quotaweave --database .\quotas.sqlite3 list
quotaweave --database .\quotas.sqlite3 show --provider openai --resource requests_per_window
quotaweave --database .\quotas.sqlite3 history --provider openai --resource requests_per_window
quotaweave --database .\quotas.sqlite3 check --config .\quotaweave-profiles.json --profile openai-work
quotaweave --database .\quotas.sqlite3 evidence --provider openai --resource model:gpt-example --scope project:proj_example
quotaweave --database .\quotas.sqlite3 rebuild-assessments --max-age-seconds 600
quotaweave --database .\quotas.sqlite3 assessment --provider openai --resource model:gpt-example --scope project:proj_example
quotaweave --database .\quotas.sqlite3 serve --config .\quotaweave-profiles.json

quotaweave profile add --config .\quotaweave-profiles.json --id openai-personal --provider openai
quotaweave profile add --config .\quotaweave-profiles.json --id openai-work --provider openai --scope-type project --scope-id proj_example
quotaweave profile list --config .\quotaweave-profiles.json
quotaweave credential set --config .\quotaweave-profiles.json --profile openai-personal --name api_key
quotaweave credential set --config .\quotaweave-profiles.json --profile openai-personal --name api_key --environment OPENAI_API_KEY
quotaweave credential set --config .\quotaweave-profiles.json --profile openai-personal --name api_key --env-file .\.env --variable OPENAI_API_KEY
quotaweave credential set --config .\quotaweave-profiles.json --profile openai-work --name admin_api_key --environment OPENAI_ADMIN_KEY
```

`list` returns all resolved statuses. `show` returns one current status and
exits with code 1 when the key is absent. `history` returns all unique retained
observations for that normalized key. Output is JSON. Invalid, missing, or
unsupported databases produce a concise error on stderr and exit with code 2.
For a zero limit with positive usage, the `utilization` field is JSON `null`
(undefined); `overage` continues to report the amount above the limit.

Quota inspection commands do not initialize databases or perform writes. The
profile commands write non-secret metadata. Credential commands prompt without
echo or explicitly import one selected variable into an approved OS credential
store; they never print the value or silently search for `.env` files. See
[provider profiles](profiles.md) for credential backends and lifecycle, and
[Python SDK](sdk.md) for shared application-service use.

`check` uses the explicit profile and a writable database. The current OpenAI
check requires an `admin_api_key` credential reference and a project scope; it
reports configured model limits, not live remaining quota. Provider response
headers can be supplied by a caller through the SDK adapter. Check failures
return safe typed JSON and a non-zero process status. No provider credential is
printed.

`evidence` queries explicit provider/resource/scope history. `assessment`
prints the latest persisted projection. `rebuild-assessments` writes a new
projection using the supplied freshness age and limited threshold; new
evidence invalidates the previous projection for its scope.

The CLI does not currently have a command for importing arbitrary rich
evidence. Use the SDK's `QuotaWeave.record_evidence()` or the authenticated,
loopback-only `POST /api/v1/evidence` API endpoint for that workflow.

`serve` starts the versioned local HTTP API over the same application services.
It binds to loopback by default, rejects non-loopback addresses, and can read
an optional bearer token from a specifically named environment variable. See
[Local HTTP API](api.md) for endpoints, authentication, and lifecycle.
