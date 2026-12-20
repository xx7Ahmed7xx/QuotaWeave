"""Parse synthetic OpenAI rate-limit response headers without network access."""

from datetime import UTC, datetime

from quotaweave.adapters import OpenAIRateLimitAdapter

headers = {
    "x-ratelimit-limit-requests": "60",
    "x-ratelimit-remaining-requests": "47",
    "x-ratelimit-reset-requests": "1s",
    "x-ratelimit-limit-tokens": "150000",
    "x-ratelimit-remaining-tokens": "149984",
    "x-ratelimit-reset-tokens": "6m0s",
}

result = OpenAIRateLimitAdapter().observe(headers, datetime.now(UTC))
for status in result.observations:
    print(
        f"{status.provider}/{status.resource}: {status.used}/{status.limit} "
        f"{status.unit}; resets at {status.reset_at}"
    )
