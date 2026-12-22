# Provider capability and evidence source matrix

This is a source inventory, not a claim of end-to-end provider integration.
“Parser tested” means mocked response parsing only; active HTTP transport and
live authorized checks are not included unless explicitly stated.

| Provider / surface | Evidence available | Access and scope | QuotaWeave status | Important limit |
| --- | --- | --- | --- | --- |
| OpenAI API response headers | Per-response request/token limit and remaining values, with reset durations | Caller supplies a response tied to an explicit project/model/profile scope | Legacy `OpenAIRateLimitAdapter` and rich `OpenAIResponseEvidenceAdapter` implemented and mocked | No cumulative billing, plan-wide quota, or proactive network check |
| OpenAI project rate-limit admin endpoint | Configured per-model requests/minute, tokens/minute, images/minute, audio MB/minute, batch input tokens/day, and requests/day where returned | Organization admin credential; project ID | `OpenAIProjectRateLimitClient` + parser implemented with stdlib transport and mocked contract tests | Configuration only, not live used/remaining; caller must explicitly supply the credential; no live request verified |
| Anthropic Admin Rate Limits API | Organization/workspace configured rate limits | Admin API key or organization admin OAuth; workspace API keys are insufficient | Documented source only; adapter not implemented | Usage and Cost Analytics is historical usage/cost data and must not be labeled live remaining quota |
| Other providers / dashboard surfaces | Provider-specific documented endpoints, response metadata, published policy, or user-authorized dashboard evidence | Must be established per provider and scope | No generic discovery or scraping | Unsupported/unknown until a source and contract are verified; dashboard scraping remains deferred/experimental |
| User-verified published policy | Explicitly supplied documented limits or pricing/capacity values | Caller provides safe source reference and scope | `PublishedPolicyEvidenceAdapter` creates policy evidence without fetching/scraping | Never treated as live used/remaining; assessment is unknown unless separate current evidence supports it |

OpenAI sources: [List project rate limits](https://developers.openai.com/api/reference/ruby/resources/admin/subresources/organization/subresources/projects/subresources/rate_limits/methods/list_rate_limits) and [Rate limits guide](https://developers.openai.com/api/docs/guides/rate-limits).

The admin parser preserves one-minute and one-day configured windows as
`window_seconds` metadata. This does not imply that the endpoint reports
current consumption or remaining quota.

Anthropic sources: [Rate Limits API](https://platform.claude.com/docs/en/manage-claude/rate-limits-api) and [Usage and Cost Analytics API](https://platform.claude.com/docs/en/manage-claude/usage-cost-analytics-api).

Adapter additions require a source contract, explicit provider/quota scope,
mocked success/partial/malformed/auth/throttle/outage/schema-drift coverage,
bounded retry behavior, credential redaction, and a clear distinction between
configured limits, historical usage, and live remaining quota. No provider
should be advertised as supported based only on a documented endpoint.
