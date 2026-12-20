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

See [OpenAI rate-limit header documentation](https://developers.openai.com/api/docs/guides/rate-limits).

## Example

Run `python examples/openai_rate_limits.py` in the project environment. It
parses synthetic headers; it performs no network request and needs no API key.
