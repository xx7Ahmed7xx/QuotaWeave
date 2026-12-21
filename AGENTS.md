# Agent instructions

## Project boundaries

- QuotaWeave is Python-first and provider-independent. LiteLLM is an optional integration, never a core dependency.
- The approved product includes a reusable SDK and standalone local service/CLI/API, with an independent routing engine and a later optional inference gateway.
- Keep domain and core code independent of SQLite and provider SDKs.
- Keep credential values outside profiles, quota databases, logs, exceptions, identifiers, telemetry and exports. Use explicit imports; do not silently scan for credentials.
- Distinguish provider evidence, published policy, dashboard-derived data, observed usage and estimates. Never claim exact quota without evidence.
- `QuotaStorage` is the current resolved-status contract. SQLite retains immutable incoming observations; future schema changes must preserve history and support migration from schema version 1.
- Preserve SQLite schema versioning, transaction boundaries, and reconciliation behavior unless a decision is documented first.
- Never add credentials, `.env` values, or machine-specific configuration to the repository.
- Follow the current owner-approved mandate for milestone commits. Never rewrite history or operate in another agent's worktree without assigned ownership.

## Before editing

1. Read this file and the relevant project docs.
2. Run `git status --short` and preserve all existing changes.
3. Inspect current code and tests before proposing edits.
4. State the design and compatibility impact before implementing cross-cutting changes.
5. For domain or storage migrations, read `docs/MIGRATION_ASSESSMENT.md` and update it before changing the schema.

## Verification

Use the existing `.venv` when available:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

Do not claim a check passed unless it ran to completion. Avoid installing dependencies or changing environment configuration unless specifically authorized.

## Collaboration

Codex is the primary implementation agent. OpenCode is an optional secondary reviewer or developer and normally works sequentially in the single main repository. Assign one owner per implementation scope and do not have two agents edit the same files concurrently. Use a temporary branch and worktree only for genuine parallel work. ChatGPT coordinates architecture and task boundaries. Review agent changes before integration, run the health check, and report which branch and files were reviewed.
