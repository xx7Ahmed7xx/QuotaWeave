# Local HTTP API

The M4 HTTP API is a thin interface over the same `QuotaWeave` application
service used by the Python SDK and CLI. It does not contain a separate
provider or assessment engine and adds no runtime dependency.

## Start and stop

Run the service against an explicit profile file and SQLite database:

```powershell
quotaweave --database .\quotaweave.sqlite3 serve --config .\profiles.json
```

The default listener is `127.0.0.1:8765`. Press Ctrl+C to stop it. The service
creates or migrates the database using the existing SQLite lifecycle.

For local bearer authentication, set a token of at least 32 non-whitespace
ASCII characters in the environment, then pass the variable's name:

```powershell
$env:QUOTAWEAVE_API_TOKEN = '<locally generated random token>'
quotaweave --database .\quotaweave.sqlite3 serve --config .\profiles.json --token-env QUOTAWEAVE_API_TOKEN
```

The CLI never accepts the token as a command-line argument and does not print
it. When a token is configured, every endpoint requires
`Authorization: Bearer <token>`. A local request example is:

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/v1/health `
  -Headers @{ Authorization = "Bearer $env:QUOTAWEAVE_API_TOKEN" }
```

The built-in server rejects non-loopback binds because it does not provide
TLS. A bearer token over cleartext HTTP is not safe for remote use. Put a
separately configured TLS proxy or secure tunnel in front of a loopback
listener if remote access is required. On a shared local machine, configure a
token because loopback connections are available to other local processes.

## API v1 endpoints

All responses are JSON, include `Cache-Control: no-store`, and use the `/api/v1`
prefix. Profile payloads contain credential references only. The API has no
endpoint for importing, reading, or returning credential values.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Service health and API version |
| GET | `/profiles` | List non-secret profile metadata |
| POST | `/profiles` | Create a profile using the version-1 profile shape |
| GET | `/profiles/{id}` | Read one profile |
| POST | `/profiles/{id}/check` | Run the configured active provider check |
| POST | `/evidence` | Validate and persist one caller-supplied evidence item |
| GET | `/statuses` | List resolved statuses |
| GET | `/statuses/{provider}/{resource}` | Read one resolved status |
| GET | `/history?provider=...&resource=...` | Read retained legacy observations |
| GET | `/evidence?provider=...&resource=...&scope=...` | Read scoped evidence |
| GET | `/assessments?provider=...&resource=...&scope=...` | Read one rebuilt assessment |
| POST | `/assessments/rebuild` | Rebuild assessment projections |

Profile creation accepts `id`, `provider`, `credentials`, `scope`, and
`settings`, matching the profile JSON format. Duplicate IDs return 409. Check
outcomes use HTTP 200 with a typed `state` and safe `reason`; the result does
not imply that provider data is live usage when the adapter reports only
configured limits. Assessment rebuild accepts `max_age_seconds` and an
optional `limited_at_or_below` threshold.

`POST /api/v1/evidence` accepts one rich evidence object using the same fields
returned by `GET /api/v1/evidence`, except `id` is omitted. Each measurement
includes `name`, `kind`, `unit`, `value` (decimal string or JSON number, or
null), `window_seconds`, and `reset_at`. Provider, resource, scope, evidence
kind, collection method, aware timestamps, confidence, and measurement values
are validated before persistence. A new item returns `201` with `created: true`;
an idempotent duplicate returns `200` with `created: false`. The request is
subject to the 64 KiB limit and the server's existing optional bearer auth and
loopback-only bind policy. New evidence invalidates that scope's assessment;
use `POST /api/v1/assessments/rebuild` with an explicit freshness policy to
rebuild it. No credential value belongs in this payload.
Credential-shaped identifiers, measurement metadata, or provenance are
rejected by domain validation; callers should use stable non-secret IDs and
safe source references.

Status records include the domain `utilization` value. When the quota limit is
zero and usage is positive, utilization is undefined and appears as JSON
`null`; `overage` remains the positive usage amount. This is valid JSON and is
not converted to infinity or an error.

Errors have the shape `{"error":{"code":"...","message":"..."}}`. The
server rejects malformed JSON, missing/duplicate required query parameters,
unknown API versions, and bodies larger than 64 KiB. Internal failures return a
generic message; request headers, bodies, and exception text are not logged or
reflected.

The server uses concurrent request handlers. `SQLiteStorage` serializes all
operations on its shared connection with a reentrant lock, preserving each
existing transaction boundary. `LocalAPIServer` supports explicit lifecycle
through `start()`/`close()`, `serve_forever()`, or a context manager.
