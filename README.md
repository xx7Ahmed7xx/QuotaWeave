# QuotaWeave

Provider-independent infrastructure intelligence for API and AI capacity.

## Project status

Early prototype — Phase 1.

## Design principles

- Python-first implementation.
- Apache License 2.0.
- Independent of LiteLLM.
- Provider-reported facts separated from estimates.
- Optional Redis for shared state.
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
- In-memory storage.
- A minimal quota state engine.

Persistence, provider adapters, API, CLI and routing are planned for later phases.

## License

Apache License 2.0. See the LICENSE file before public distribution.