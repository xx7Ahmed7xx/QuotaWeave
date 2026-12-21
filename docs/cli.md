# Command-line interface

The `quotaweave` executable is installed by the project entry point.
`list`, `show`, and `history` require an existing SQLite database and open it
read-only. Profile/credential commands use an explicitly selected JSON config
file and do not require a database.

```powershell
quotaweave --database .\quotas.sqlite3 list
quotaweave --database .\quotas.sqlite3 show --provider openai --resource requests_per_window
quotaweave --database .\quotas.sqlite3 history --provider openai --resource requests_per_window

quotaweave profile add --config .\quotaweave-profiles.json --id openai-personal --provider openai
quotaweave profile list --config .\quotaweave-profiles.json
quotaweave credential set --config .\quotaweave-profiles.json --profile openai-personal --name api_key
quotaweave credential set --config .\quotaweave-profiles.json --profile openai-personal --name api_key --environment OPENAI_API_KEY
quotaweave credential set --config .\quotaweave-profiles.json --profile openai-personal --name api_key --env-file .\.env --variable OPENAI_API_KEY
```

`list` returns all resolved statuses. `show` returns one current status and
exits with code 1 when the key is absent. `history` returns all unique retained
observations for that normalized key. Output is JSON. Invalid, missing, or
unsupported databases produce a concise error on stderr and exit with code 2.

Quota inspection commands do not initialize databases or perform writes. The
profile commands write non-secret metadata. Credential commands prompt without
echo or explicitly import one selected variable into an approved OS credential
store; they never print the value or silently search for `.env` files. See
[provider profiles](profiles.md) for credential backends and lifecycle.

M1 profile management does not yet validate keys, query provider quota, or
ingest model requests. Provider checks and proxy integrations are later
milestones.
