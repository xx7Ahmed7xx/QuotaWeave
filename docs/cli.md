# Command-line interface

The `quotaweave` executable is installed by the project entry point. Every
command requires `--database PATH` and opens the existing SQLite database in
read-only mode.

```powershell
quotaweave --database .\quotas.sqlite3 list
quotaweave --database .\quotas.sqlite3 show --provider openai --resource requests_per_window
quotaweave --database .\quotas.sqlite3 history --provider openai --resource requests_per_window
```

`list` returns all resolved statuses. `show` returns one current status and
exits with code 1 when the key is absent. `history` returns all unique retained
observations for that normalized key. Output is JSON. Invalid, missing, or
unsupported databases produce a concise error on stderr and exit with code 2.

The CLI does not initialize databases or perform writes. It does not ingest
provider data; applications can use `OpenAIRateLimitAdapter` and the storage
contract directly. Schema upgrades, saves, and rebuilds remain library-level
operations.
