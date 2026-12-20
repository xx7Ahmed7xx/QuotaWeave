# QuotaWeave project charter

## Purpose

QuotaWeave is an independent, Python-first infrastructure intelligence library for representing and inspecting API and AI capacity. It normalizes provider quota observations while preserving their source and confidence. It is not a provider gateway or model-routing service.

## Principles

- Provider-independent domain types and core interfaces.
- Provider-reported facts remain distinguishable from observed, estimated, and unknown information.
- Persistence backends implement small contracts; optional infrastructure is not a runtime dependency of the core.
- Reconciliation is deterministic and explainable.
- Keep the project independent of LiteLLM.
- Test behavior at the domain, storage, and integration boundaries.

## Current scope

Implemented: normalized quota model, source/confidence metadata, in-memory reconciliation, SQLite observation history and resolved statuses, a minimal engine, a transport-independent OpenAI response rate-limit header adapter, and a read-only CLI. There are no Redis backend, HTTP API, routing, or forecasting features.

## Quality bar

Changes preserve existing public behavior unless an intentional change is documented. Run pytest and Ruff using the project environment. Keep credentials and local configuration out of source control.
