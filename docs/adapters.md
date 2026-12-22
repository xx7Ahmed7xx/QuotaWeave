# Provider adapters

## Contract

`QuotaProviderAdapter.observe(headers, observed_at)` accepts response metadata supplied by the caller and returns an `AdapterResult`. It does not own HTTP clients, authentication, retries, or credential storage. Failures use `AdapterError` with a stable `AdapterErrorCode`; messages omit raw header values.

## OpenAI response rate-limit headers

`OpenAIRateLimitAdapter` recognizes these groups:

| Dimension | Headers | Resource | Unit |
| --- | --- | --- | --- |
| Request | `x-ratelimit-limit-requests`, `x-ratelimit-remaining-requests`, optional `x-ratelimit-reset-requests` | `requests_per_window` | requests |
| Token | `x-ratelimit-limit-tokens`, `x-ratelimit-remaining-tokens`, optional `x-ratelimit-reset-tokens` | `tokens_per_window` | tokens |
| Project token | `x-ratelimit-limit-project-tokens`, `x-ratelimit-remaining-project-tokens`, optional `x-ratelimit-reset-project-tokens` | `project_tokens_per_window` | tokens |

OpenAI documents these as response rate-limit metadata. Reset headers are
durations such as `1s`, `6m0s`, or `250ms`, converted to absolute timestamps
relative to the supplied `observed_at`. Missing dimensions are omitted;
partially present dimensions raise an explicit error. Negative remaining
values are preserved as over-limit `used` values. Unknown headers are ignored.

The adapter labels observations provider-reported with confidence 1.0. It
does not infer accumulated usage, billing, retry delays, or plan-wide quotas.
The HTTP caller is responsible for supplying headers from a response associated
with the intended account/project/model scope.

`OpenAIResponseEvidenceAdapter` wraps that parser and attaches explicit
profile/scope identity, response-header collection method, typed limit/used
measurements, and an optional caller-supplied safe source reference. It
preserves reset semantics and remains passive: the caller supplies response
headers, timestamp, scope and optional provenance; none are inferred.

See [OpenAI rate-limit header documentation](https://developers.openai.com/api/docs/guides/rate-limits).

## Example

Run `python examples/openai_rate_limits.py` in the project environment. It
parses synthetic headers; it performs no network request and needs no API key.

## Active provider checks

`PublishedPolicyEvidenceAdapter` creates policy evidence from values already
verified by the caller. It performs no web access or dashboard scraping,
requires a provenance reference, and marks the evidence as `published_policy`
with the `documentation` collection method. It cannot report current use or
remaining quota.

`ActiveProviderAdapter` is a response-parsing port. Transport, profile lookup,
credential resolution, and request execution belong to the application layer.
`ActiveCheckResult` distinguishes success, auth failure, unsupported capability,
temporary unavailability, and invalid response. `RetryPolicy` is bounded,
honors a supplied `Retry-After` as a delay floor (capped by policy), and never
retries auth or invalid-response states.
`normalize_http_failure()` maps authorization rejection, missing endpoints,
throttling, server errors, and other client errors to typed results without
retaining response bodies or headers.

`OpenAIProjectRateLimitAdapter` parses the documented project rate-limit
response from `GET /v1/organization/projects/{project_id}/rate_limits`. It
requires the caller to have obtained the response with an appropriately
authorized OpenAI organization admin credential. The adapter only parses a
response; it does not send requests, resolve credentials, or retry. It reports
configured per-model request/token and recognized capacity limits as provider
reported configuration. Recognized fields include one-minute request, token,
image, and audio-megabyte limits, plus one-day batch input-token and request
limits. Their `window_seconds` values are 60 or 86,400 as documented; they
remain configured maxima, never observed consumption. That endpoint does not
provide live current usage or remaining quota, so the parser does not
fabricate either. Unknown response fields are ignored; an entry with no
recognized measurement is marked unsupported. Malformed recognized fields
fail as invalid response.

The endpoint and permission contract are documented by [OpenAI's List project
rate limits API](https://developers.openai.com/api/reference/ruby/resources/admin/subresources/organization/subresources/projects/subresources/rate_limits/methods/list_rate_limits).
Only mocked parser behavior has been tested. No live provider request was
made, and provider schema changes remain possible.

`OpenAIProjectRateLimitClient.check()` performs this GET using the standard
library transport. The caller explicitly passes the admin credential for that
call; the client does not persist it, include it in evidence/provenance, or
attach response bodies to errors. The transport uses a 10-second timeout and a
2 MB response cap. Temporary statuses use at most the configured retry count
and honor capped `Retry-After`; authorization and malformed-response failures
are not retried. An application layer should resolve the profile's credential
reference before calling it. Only fake-transport tests have run; no live check
has been performed.
