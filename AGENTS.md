# Agent instructions

## Project boundaries

- QuotaWeave is Python-first and provider-independent. Do not add a LiteLLM runtime dependency.
- Keep domain and core code independent of SQLite and provider SDKs.
- `QuotaStorage` is the resolved-status contract. SQLite additionally retains immutable incoming observations.
- Preserve SQLite schema versioning, transaction boundaries, and reconciliation behavior unless a decision is documented first.
- Do not add credentials, `.env` files, or machine-specific configuration to the repository.
- Do not create commits, rewrite history, or operate in another agent's worktree unless requested.

## Before editing

1. Read this file and the relevant project docs.
2. Run `git status --short` and preserve all existing changes.
3. Inspect current code and tests before proposing edits.
4. State the design and compatibility impact before implementing cross-cutting changes.

## Verification

Use the existing `.venv` when available:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

Do not claim a check passed unless it ran to completion. Avoid installing dependencies or changing environment configuration unless specifically authorized.

## Collaboration

Codex is the primary implementation agent. OpenCode is an optional secondary reviewer or developer and normally works sequentially in the single main repository. Assign one owner per implementation scope and do not have two agents edit the same files concurrently. Use a temporary branch and worktree only for genuine parallel work. ChatGPT coordinates architecture and task boundaries. Review agent changes before integration, run the health check, and report which branch and files were reviewed.
