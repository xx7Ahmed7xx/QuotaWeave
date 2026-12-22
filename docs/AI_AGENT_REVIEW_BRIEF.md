# QuotaWeave — Independent AI Agent Review Brief

> **Archived historical snapshot — 2026-12-21.** This brief records the
> repository state and proposed direction at the time it was written. Its
> repository snapshot below is stale and must not be used as a description of
> the current implementation. See `PROJECT_STATE.md` and `ARCHITECTURE.md` for
> current project status. It is retained as historical review context.

This brief is for independent architecture, security, and implementation-plan
reviews. It describes the verified repository state separately from the
approved product direction. Reviewers should not treat proposed details below as
implemented behavior or as permission to modify code.

## Review request

Please independently cross-check this project and proposed direction. Do not
read, request, print, or transmit API keys, `.env` values, credentials, or
private provider account data. Do not edit files or run provider requests.
Return a written review with:

1. Critical architecture or security issues in the proposed direction.
2. Missing requirements, assumptions, or conflicting terminology.
3. Provider data-source feasibility and what cannot be determined reliably.
4. Credential profile and cross-platform secret-store recommendations.
5. A staged implementation order with testable acceptance criteria.
6. LiteLLM and other proxy integration options, including version risks.
7. Any proposals that should be rejected or deferred, with reasons.

Use current primary documentation for provider and LiteLLM claims, and cite
the exact page and date/version checked. Clearly label verified facts,
recommendations, and speculation. Do not start implementation.

## Repository snapshot

- Repository: `<historical local checkout>`
- Branch: `main`
- Latest commit: `c6daeb2b7b1d68a8bfd3018ceb6ded48156e143c` —
  `test: verify packaged end-to-end quota workflow`
- Working tree: documentation changes are uncommitted. At brief creation,
  `README.md`, `docs/ARCHITECTURE.md`, `docs/BUILD_LOG.md`,
  `docs/DECISIONS.md`, `docs/PROJECT_CHARTER.md`, `docs/PROJECT_STATE.md`,
  and `docs/ROADMAP.md` are modified; `docs/litellm-bridge.md` is untracked.
  Do not overwrite these changes.
- Latest verification on Python 3.13.5: `pytest -q` — **66 passed**;
  `ruff check .` — **all checks passed**; `git diff --check` — passed.
- Project declares Python `>=3.11`; subsequent M3 wheel-install verification
  passed the full suite on Python 3.11.9, 3.12.10, and 3.13.5 (Windows x64).
  See [the compatibility matrix](compatibility.md) for exact environments and
  verification details.
- No LiteLLM runtime dependency exists. No provider credentials or live
  provider requests were used in tests.

## Implemented today

QuotaWeave is currently a Python library with a small read-only inspection
CLI. It is not yet a user-facing credential manager, quota-discovery program,
local service, hosted service, or routing integration.

- Immutable provider-independent `QuotaStatus` observations with normalized
  provider/resource identifiers, source, confidence, limit, usage, and
  timestamps.
- Deterministic reconciliation in the in-memory and SQLite stores.
- SQLite schema version 1 with immutable observation history, idempotent
  observation identity, one resolved current status per provider/resource,
  transactions, rebuild, and restart recovery.
- A transport-independent adapter contract and one OpenAI response-header
  adapter. It parses request, token, and project-token limit/remaining/reset
  headers supplied by a caller. It does not make HTTP requests or handle
  credentials.
- Read-only `quotaweave list`, `show`, and `history` CLI commands over an
  existing SQLite database. It cannot initialize a database or collect
  observations.
- No Redis, HTTP API, automatic provider checks, API-key management, account
  discovery, LiteLLM connector, ranking strategy, routing, or forecasting.

Current reconciliation uses source authority, timestamp, confidence, then a
deterministic tie-break. Current source labels are provider-reported,
observed, estimated, and unknown. Current observations are indexed by
provider/resource, not by credential or deployment.

## Product direction from the owner

The desired product should be useful directly to an individual, even when
they do not have their own application. It should eventually support:

1. A local-first command-line workflow for managing provider profiles,
   checking quota, and inspecting usage/status.
2. Provider-specific adapters that use the best available authorized,
   scriptable source: dedicated quota/account endpoints, response metadata,
   dashboard-derived information, published quota/free-tier information, and
   usage QuotaWeave observes or computes.
3. A local API/service for integrations, with hosted use as an optional
   later mode rather than a requirement.
4. Integrations with LiteLLM and similar proxies, where QuotaWeave supplies
   availability/ranking signals while the proxy continues to execute model
   requests and manage its own credentials/retries/fallbacks.
5. Routing that can include local models and online fallback, according to
   configured model order/ranking and quota/availability policy.

The owner-approved product mandate establishes these directions. Specific
schemas, provider coverage, credential backends, and integration versions
still require implementation design and tests. The charter and roadmap are
being reconciled to the approved mandate.

## Proposed profile and credential shape

A key alone is insufficient. A profile needs a provider/integration type,
stable profile identifier, required credential references, account/project
identity and quota scope, endpoint/region/tenant settings where relevant, and
optional model/deployment mappings. Username/email may identify an account but
are not authorization by themselves. Providers may require API keys, OAuth,
project identifiers, or interactive authorization.

A versioned JSON file is the current proposed metadata format. Example only;
this schema is not implemented or final:

```json
{
  "version": 1,
  "profiles": [
    {
      "id": "openai-personal",
      "provider": "openai",
      "credentials": {
        "api_key": {
          "source": "keyring",
          "name": "quotaweave/openai-personal"
        }
      },
      "scope": {
        "type": "project",
        "id": "project-alias"
      },
      "settings": {}
    }
  ]
}
```

The proposed JSON contains metadata and secret references, not raw secret
values. The user should be able to enter a key directly through a hidden CLI
prompt or explicitly import it from a selected `.env`/config source. Avoid
silent recursive `.env` discovery. A LiteLLM import should be explicit because
LiteLLM deployments can reference environment variables or use secret-manager
and database arrangements; there is no single guaranteed key file to scan.

Credential storage should sit behind a platform-neutral interface. Candidate
backends include Windows Credential Manager, Linux Secret Service when
available, macOS Keychain, and explicit environment/deployment-secret
injection for headless systems. A portable encrypted vault is a separate
option requiring passphrase, authenticated encryption, backup, and recovery
design. Do not put raw credentials in SQLite observations, logs, identifiers,
exceptions, or telemetry. Quota data storage and secret storage should be
separate.

## Provider data semantics and feasibility

Provider adapters may offer active account checks, passive observation of
requests made by another runtime, or both. The adapter must document the
method, evidence/source, timestamp, confidence, scope, and limits of each
result.

Keep these concepts distinct:

- **Provider-reported current status:** an authenticated documented endpoint
  or response header. It may still represent a request, model, project, or
  organization scope rather than an individual key.
- **Published policy:** pricing/free-tier/docs material. Useful as a
  documented baseline, but it may be stale or differ from account-specific
  grants and is not live remaining quota.
- **Dashboard-derived:** potentially useful but fragile; MFA, page changes,
  bot defenses, or provider terms can block it. Treat as experimental and
  never silently report ambiguous scraped data as verified current quota.
- **Observed usage:** counts QuotaWeave can see from requests. It misses
  traffic outside its observation path.
- **Estimated/computed usage or rate:** derive from observed calls or model
  token estimates and explicitly report window/assumptions. Do not call this
  official remaining quota or an official provider limit.

Some providers expose no accessible quota signal. The product can always
return a category such as available, limited, exhausted, stale, unsupported,
temporarily unavailable, authentication failure, or unknown; it cannot
promise exact current quota without evidence. Never guess free versus paid
tier from a generic limit value. Model health/capability and local-model
availability are related routing signals but are not quota.

Refresh policies must be source-specific and bounded. Respect rate limits and
`Retry-After`; use bounded exponential backoff with jitter where appropriate;
do not loop on invalid credentials. Distinguish permanent unsupported
capability from temporary outage/staleness. Maintain provider capability
metadata, endpoint references, parser/error contract tests, and review them
when providers change. Good-faith upkeep cannot guarantee advance detection
of every provider change.

## Proxy integration direction

For requests that already pass through LiteLLM, the preferred low-secret
coupling is to correlate response metadata/errors with a stable deployment
identifier, then feed observations to QuotaWeave. A later local API/bridge can
provide current availability and ranking signals. LiteLLM remains responsible
for the actual model request, configured credentials, retries, cooldowns, and
fallback execution. Raw keys should not be copied into route logs or used as
deployment identity.

For proactive checks, QuotaWeave may need a profile credential and
provider-specific settings. Use the minimum authorized scope. The exact
LiteLLM extension point and supported version range must be contract-tested;
plugins that filter candidates and custom strategies that replace selection
have different effects and may interact differently with built-in routing.
Do not claim the connector exists before implementation and test.

## Suggested review questions

- Is local-first plus optional hosted service a coherent security boundary?
- Should account/provider secrets be held only in OS credential stores, or
  should a portable encrypted vault be included? What are the headless Linux
  and container paths?
- Is the proposed profile JSON adequate for multiple credentials, tenants,
  regions, account scopes, model deployments, and proxy references?
- How should static published policy be versioned, attributed, refreshed, and
  expire? Should dashboard scraping be excluded from the initial release?
- What result schema can represent provider-reported limits, published
  limits, observed usage, estimated rates, freshness, and auth/temporary
  failures without collapsing their meaning?
- Which provider integrations have accessible, documented quota endpoints or
  response metadata? Which can only provide usage estimates or unknown state?
- How should usage be observed for calls through LiteLLM and alternative
  proxies without becoming coupled to one vendor's secrets or internals?
- How should multiple concurrent calls avoid routing from stale quota data?
- What are safe, testable first milestones, and which features should be
  explicitly deferred?

## Existing project documents

- `AGENTS.md` — project boundaries and working rules.
- `docs/PROJECT_CHARTER.md` — current charter (needs reconciliation with the
  new direction after review).
- `docs/ARCHITECTURE.md` — current implementation architecture and bridge
  boundary summary.
- `docs/ROADMAP.md` — implemented phases and later candidates.
- `docs/DECISIONS.md` — approved decisions plus D-010, explicitly marked as a
  proposal rather than implementation approval.
- `docs/PROJECT_STATE.md` and `docs/BUILD_LOG.md` — implementation and
  verification history.
- `docs/cli.md`, `docs/storage.md` — current CLI and storage behavior.
- `docs/litellm-bridge.md` — detailed bridge/profile proposal.
