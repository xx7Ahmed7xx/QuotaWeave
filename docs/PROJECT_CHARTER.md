# QuotaWeave project charter

## Purpose

QuotaWeave is a provider-independent, Python-first AI quota, usage, capacity, availability, and routing intelligence platform. It serves both as a reusable Python SDK and as a standalone local service with CLI and HTTP API. It must be useful to an individual without requiring an application, inference proxy, or hosted account. It supports future proxy and local-inference integrations.

## Principles

- Provider-independent domain types and core interfaces.
- Provider-reported facts remain distinguishable from observed, estimated, and unknown information.
- Persistence backends implement small contracts; optional infrastructure is not a runtime dependency of the core.
- Reconciliation is deterministic and explainable.
- Keep the project independent of LiteLLM.
- Separate evidence/provenance, measurements, immutable observations, freshness, confidence, assessments, and routing signals.
- Keep actual credentials outside quota data storage and configuration exports.
- Routing decisions are an independent core capability; request execution is isolated in a separate optional gateway.
- Test behavior at the domain, storage, and integration boundaries.

## Current implementation

The implemented foundation includes normalized quota and evidence models,
deterministic reconciliation, immutable SQLite observation/evidence history,
rebuildable assessments, explicit provider profiles and credential references,
an OpenAI check adapter, the Python SDK, standalone CLI, and standard-library
local HTTP API over those shared services. Independent routing is implemented
as a pure advisory decision engine. A provider-independent integration
contract and optional LiteLLM candidate-filter plugin are implemented. The
separate OpenAI-compatible inference gateway is optional; other proxy and
inference-provider adapters remain future work.

## Approved product scope

The full approved product includes provider/account profiles, secure credential management, authorized provider quota checks, passive request observation, provider-specific adapters, published policy information, observed and estimated usage, multidimensional quota measurements, evidence provenance/confidence/freshness, historical observations and assessments, capacity and availability intelligence, Python SDK, CLI, local HTTP service, independent routing engine, optional proxy integrations, and a separate optional inference gateway. Redis may be added as an optional distributed backend; it is not required by the core. The approved roadmap and acceptance criteria are in `docs/ROADMAP.md`.

`docs/litellm-bridge.md` documents the implemented LiteLLM routing plugin and
its version limits. LiteLLM remains optional and never a core dependency.

## Quality bar

Changes preserve existing public behavior unless an intentional change is documented. Run pytest and Ruff using the project environment. Keep credentials and local configuration out of source control.
