# LiteLLM bridge

**Status: M6 implemented for LiteLLM 1.114.2.** The provider-independent
contract and optional routing-plugin adapter are implemented and contract
tested. LiteLLM remains optional. This document preserves future bridge
directions and records the current integration's limits.

## Goal

Let LiteLLM continue to own provider requests and credentials while QuotaWeave
maintains quota availability observations and supplies explainable routing
signals. The bridge should let an operator rank configured deployments and
avoid deployments that are known to be unavailable, while preserving
LiteLLM's retry and fallback handling.

This needs explicit provider profiles, not bare keys. A profile identifies
the provider and integration, one or more credential references, relevant
account or project identity, and provider-specific connection settings. A
provider may require an API key, OAuth token, account/project id, or an
interactive authorization flow; a username or email alone is only an
identifier, not authorization. A configured deployment is the initial routing
identity. Its provider's documented quota scope must be recorded separately:
multiple credentials can share an organization-level limit.

## Proposed data flow

1. LiteLLM loads its normal model/deployment configuration and resolves the
   provider credential using its existing secret mechanism.
2. A bridge maps the selected deployment to a stable, non-secret deployment
   identifier and quota scope. It must not receive or persist the raw key.
3. After a provider response, a hook passes supported response metadata and
   the observation time to the appropriate QuotaWeave adapter. The adapter
   emits normalized observations; SQLite retains history and resolves current
   status.
4. Before a later request is routed, the optional LiteLLM routing plugin maps
   `RoutingContext.candidate_models` through an explicit non-secret candidate
   signal mapping. It removes candidates only for explicit exhausted quota or
   explicit caller constraints and publishes the QuotaWeave rank order,
   evidence, scope, freshness, and reasons in `context.signals`.
5. LiteLLM's native selection strategy still chooses among retained
   candidates. Its plugin API filters candidates but does not accept an
   ordering preference. QuotaWeave rank/explanation signals are observable and
   available for future consumers; they do not replace LiteLLM weights or
   priority. If all mapped candidates are exhausted, the plugin preserves the
   original pool so native health, cooldown, retry, and fallback behavior can
   proceed.
6. The integration records candidate-level routing reasons and applied policy.
   The plugin cannot know which deployment LiteLLM ultimately selects or why
   native execution falls back. It must never include credentials or raw
   provider headers in signals/logs.
7. LiteLLM still executes the request and owns retries, cooldowns, and
   fallbacks. QuotaWeave's signal is advisory; provider errors remain the
   final runtime check.

The implementation uses the documented async routing plugin contract and was
tested against LiteLLM 1.114.2 on Python 3.13.5/Windows x64. See
[`routing.md`](routing.md) and [`compatibility.md`](compatibility.md). Official
references: [Routing Plugins](https://docs.litellm.ai/docs/routing_plugins) and
[Strategies and routing groups](https://docs.litellm.ai/docs/router/learn/strategies).

## Implemented adapter

Install the optional package extra with `pip install "quotaweave[litellm]"`.
Construct `LiteLLMQuotaWeavePlugin` with an explicit map from exact
`RoutingContext.candidate_models` IDs (provider/model identifiers) to
provider-independent `RouteCandidate` snapshots. Do not put API credentials
in this map. Configure the instance in `Router(plugins=[plugin])` for the
LiteLLM Python SDK. This adapter has not been verified as a Proxy YAML plugin;
the current LiteLLM docs limit Proxy YAML routing plugins to the complexity
auto-router configuration surface.

The adapter calls the core `RoutingIntegration` contract and M5 planner. It
excludes explicit `exhausted` status and caller-supplied hard constraints.
Unknown, stale, unsupported, temporary/auth check failures, and unmapped new
deployments are retained. If every candidate is marked exhausted, the
original pool is retained (fail open); LiteLLM remains the authority for its
own operational health and fallback behavior. The plugin's `quotaweave`
signal includes preference, rank IDs, retained/excluded IDs, per-candidate
state/evidence/scope/freshness/reasons, and unmapped IDs. It contains no
credential or raw request data.

LiteLLM plugins run only on async Router entry points in the supported
version; synchronous calls are not supported by this adapter. LiteLLM docs
also state that candidate filtering is include/exclude only and that an empty
plugin pool aborts. QuotaWeave therefore preserves the original pool when
quota-only exhaustion would otherwise remove every candidate. The plugin does
not apply QuotaWeave soft ordering to LiteLLM selection. A future custom
routing-strategy adapter may consume the same decision contract, but it is
explicitly outside M6.

## Proposed provider profile configuration

No configuration format is implemented. A versioned JSON profile file is a
reasonable initial direction because one entry needs to describe more than a
credential. It should hold provider/integration type, stable profile id,
references to required credentials, account/project scope, endpoint or region
overrides, and optional model/deployment mappings. Provider-specific fields
should be validated by that provider's adapter rather than guessed by the
core.

For example, a non-secret profile file could look like this:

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

The API key value is intentionally absent. A CLI can prompt for it without
echo and write it to the selected credential store, or import it from a
user-selected `.env`/configuration source into that store. An environment
reference such as `OPENAI_API_KEY` can also be used for deployments that
already manage secrets that way. Reusing a LiteLLM deployment config should be
an explicit import/connector; do not assume LiteLLM keeps every credential in
one file or automatically search unrelated files.

The credential store should have a platform-neutral interface. Candidate
backends include Windows Credential Manager, Linux Secret Service where
available, macOS Keychain, and explicit environment/secret-manager injection
for headless deployments. An optional portable encrypted vault is a separate
decision: it requires a passphrase/unlock design, authenticated encryption,
backup and recovery behavior, and should not be implemented as custom crypto.

Do not use a plain text list of API keys as QuotaWeave input. Do not store raw
keys in SQLite, observation identifiers, logs, exceptions, or telemetry. A
stable configured deployment id is preferred over deriving an identity from a
key. The same key may be used by several deployment entries, and several keys
may share one provider account quota.

Any command that loads configuration should accept an explicit path, validate
its contents, and never silently load `.env` files. Environment variable names
and provider settings are configuration; environment variable values are
secrets. Reject unknown provider types and flag ambiguous quota scopes rather
than silently assuming per-key limits.

## Quota knowledge and limits

- A provider adapter may support active quota/account queries, passive
  response observation, or both. A user-supplied key and profile settings do
  not guarantee the provider offers an endpoint for current quota.
- Provider information may come from different evidence classes: live
  account/limits endpoints, response headers, a provider dashboard, published
  documentation/pricing/free-tier terms, or usage observed by QuotaWeave. Keep
  the method, source URL or endpoint, provider/account scope, observation
  time, and confidence with the result. Public documentation describes
  published policy and may not reflect account-specific overrides or recent
  changes. Dashboard-derived data should be marked as such.
- Computed usage is a separate result from provider-reported remaining quota.
  QuotaWeave may calculate observed token/request consumption from calls it
  can see, or estimate future usage from a model and request. Label it
  `observed` or `estimated`, include its time window and assumptions, and do
  not present a computed rate (for example, tokens per minute) as an official
  provider limit or exact remaining balance.
- For active checks, prefer documented provider quota, account, billing, or
  usage APIs and officially supported SDK/CLI interfaces. Use only the
  minimum provider permission needed and preserve the endpoint's actual scope
  and semantics. If a provider requires account-level OAuth, a user-scoped
  access token or interactive authorization is preferable to collecting an
  account password.
- Dashboard scraping is a last-resort, explicitly opt-in experimental
  connector, not a reliable provider contract. It can break when pages change,
  be blocked by MFA or bot checks, or conflict with provider terms. Never
  imply verified quota when a scrape is incomplete or ambiguous; do not store
  browser passwords or session cookies as a routine integration method.
- Refresh policy should be source-specific and bounded. Recheck on a suitable
  schedule and after relevant request outcomes; cache results with their
  fetched-at time and mark them stale after a documented threshold. Respect
  provider rate limits and `Retry-After`; avoid turning quota checks into a
  source of extra charge or lockouts.
- Separate temporary failures from unsupported capability. Network errors,
  timeouts, provider 5xx, and retryable rate limits may use bounded
  exponential backoff with jitter and `Retry-After` when available. Invalid
  credentials should request user action rather than loop. A provider with no
  implemented or accessible quota source is `unsupported`; a provider whose
  check is temporarily failing is `temporarily_unavailable` (or stale with an
  explicit error). These states must not be collapsed into "quota exhausted."
- Provider adapters need versioned capability metadata and contract tests for
  parsers and error cases. Keep endpoint and documentation references with
  each adapter and review them when providers change. The project can make a
  good-faith effort to stay current but cannot guarantee every provider
  change is detected before it affects an integration.
- Response headers can describe a rate limit for the request that just ran;
  they do not necessarily reveal billing tier, account balance, or all
  available models.
- Provider limits can be scoped to a key, project, organization, model, or
  shared account. The bridge must not label a status "per key" unless the
  provider confirms that scope.
- Proactive discovery is provider-specific. Add it only for documented quota
  endpoints and keep it separate from response-header observation.
- A missing, stale, unsupported, or conflicting observation is not proof that
  a deployment is unavailable. Policy must define how unknown state is
  handled; a safe initial routing default is to preserve normal LiteLLM
  behavior and use its response/error handling.
- The tool can always report a result category (for example, known available,
  limited, exhausted, stale, unsupported, authentication failure, or unknown),
  but it cannot promise exact live quota when the provider exposes no
  accessible signal and no observed calls exist.
- Concurrent requests can consume quota after a status read. Strong
  reservations or exact remaining-token predictions are not available from
  this observation model.
- Free versus paid tier is account metadata, not inferable from generic
  rate-limit headers. Do not guess it from limit size.

## Deferred bridge work

1. Deployment identity and mapping of provider, model group, credential
   reference, and provider quota scope.
2. Whether a future release observes only normal responses or also polls
   documented provider quota endpoints.
3. Provider-specific freshness thresholds and documented source update policy.
4. Concurrency behavior and whether any reservation mechanism is needed.
5. Final profile JSON schema and how provider scope maps to deployment IDs
   without exposing credential values.
6. Routing audit retention and additional redaction tests for future logging.
7. Supported version ranges for additional proxy integrations.
8. How a later direct LiteLLM custom-strategy adapter can safely consume M5
   ranking while preserving LiteLLM checks and fallback behavior.

## Current status

The M6 LiteLLM async routing plugin and generic integration contract are
implemented. The plugin does not observe response headers yet, does not poll
quota endpoints, does not load proxy configuration or credentials, and does
not apply QuotaWeave's soft ranking to LiteLLM's native selector. It receives
only non-secret candidate IDs and caller-supplied QuotaWeave route snapshots.
The CLI still does not discover LiteLLM files or runtime state. Provider data
collection and the future inference gateway remain separate concerns.
