# Provider profiles and credentials

Profiles describe a provider and account/project scope. The shared SDK/CLI
application service now uses an explicit profile and its `admin_api_key`
reference for the supported OpenAI project rate-limit check. Other profile
operations remain metadata/credential management; see [SDK usage](sdk.md) and
the [provider capability matrix](provider-capabilities.md).

## Explicit profile file

Every command names its profile file with `--config`. QuotaWeave does not
search the current directory or recursively scan for `.env` files.

```powershell
quotaweave profile add --config .\quotaweave-profiles.json `
  --id openai-personal --provider openai `
  --scope-type project --scope-id my-project

quotaweave profile list --config .\quotaweave-profiles.json
```

For the current OpenAI active project check, use `--scope-type project` and
store the provider project ID in `--scope-id`. The check expects a separate
`admin_api_key` credential reference; it does not treat an ordinary inference
project key as an organization admin key.

The versioned JSON file contains provider/profile ids, scope, settings, and
credential references only. Never put raw key, password, OAuth token,
authorization header, or secret values in it. Profile ids and scopes do not
prove what quota boundary the provider actually enforces; adapter docs must
declare that.

## Credential input

Prompt for a key without echoing it. The value is stored in the supported OS
credential store, and JSON receives only a reference:

```powershell
quotaweave credential set --config .\quotaweave-profiles.json `
  --profile openai-personal --name api_key
```

For a user-selected `.env` file, import one named assignment into the OS
credential store. The file is read but not modified; shell evaluation,
variable interpolation, and other assignments are not processed:

```powershell
quotaweave credential set --config .\quotaweave-profiles.json `
  --profile openai-personal --name api_key `
  --env-file .\.env --variable OPENAI_API_KEY
```

For environments that already manage secrets, store only an environment
variable reference:

```powershell
quotaweave credential set --config .\quotaweave-profiles.json `
  --profile openai-personal --name api_key --environment OPENAI_API_KEY
```

The environment reference is resolved only when application code requests
that credential. Profile listing does not read environment values.

## Storage and safety

- Windows uses the native Windows Credential Manager backend; macOS uses
  Keychain; Linux uses the Secret Service backend when available.
- Unknown, file, null, environment, and third-party keyring backends are
  rejected. If no approved secure backend is usable, hidden-prompt/file import
  fails clearly. It does not fall back to plaintext.
- Headless systems should use explicit environment/deployment-secret
  references. A portable encrypted vault is not part of M1.
- On non-Windows platforms, the JSON file is atomically written with owner-only
  permissions where supported. On Windows, its ACL inherits from the parent
  directory; the file has no secret value.
- Direct prompt input is not placed in command arguments or shell history.
- If a profile has keyring credentials, `profile remove` requires
  `--delete-credentials`; this makes secret deletion explicit and avoids
  orphaned keyring entries.
- `credential remove` removes a credential reference and its referenced
  keyring entry. Credential cleanup can fail independently of atomic profile
  JSON writing; errors report possible incomplete cleanup without revealing
  values.

QuotaWeave does not automatically infer provider scope from a key, validate all
provider key types, discover free/paid tiers, read LiteLLM runtime memory, or
route requests. The OpenAI admin check calls only its documented configured
rate-limit endpoint and requires the caller to provide a suitable admin
credential reference and project scope.
