from datetime import UTC, datetime, timedelta

import pytest

from quotaweave.adapters import (
    AdapterError,
    AdapterErrorCode,
    OpenAIRateLimitAdapter,
    QuotaProviderAdapter,
)
from quotaweave.domain.models import ObservationSource

OBSERVED_AT = datetime(2025, 4, 5, 12, tzinfo=UTC)


def test_openai_adapter_satisfies_transport_independent_contract():
    adapter: QuotaProviderAdapter = OpenAIRateLimitAdapter()
    result = adapter.observe(
        {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "47",
        },
        OBSERVED_AT,
    )
    assert result.provider == "openai"
    assert result.observations[0].used == 13


def test_parses_request_and_token_dimensions_and_relative_resets():
    result = OpenAIRateLimitAdapter().observe(
        {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "47",
            "x-ratelimit-reset-requests": "1s",
            "x-ratelimit-limit-tokens": "150000",
            "x-ratelimit-remaining-tokens": "149984",
            "x-ratelimit-reset-tokens": "6m0s",
        },
        OBSERVED_AT,
    )
    requests, tokens = result.observations
    assert (requests.resource, requests.limit, requests.used, requests.unit) == (
        "requests_per_window",
        60,
        13,
        "requests",
    )
    assert requests.reset_at == OBSERVED_AT + timedelta(seconds=1)
    assert (tokens.resource, tokens.limit, tokens.used, tokens.unit) == (
        "tokens_per_window",
        150000,
        16,
        "tokens",
    )
    assert tokens.reset_at == OBSERVED_AT + timedelta(minutes=6)
    assert all(item.source == ObservationSource.PROVIDER_REPORTED for item in result.observations)
    assert all(item.confidence == 1.0 for item in result.observations)


def test_header_names_are_case_insensitive_and_provider_is_normalized():
    result = OpenAIRateLimitAdapter("  My-OpenAI  ").observe(
        {
            "X-RateLimit-Limit-Requests": "5",
            "X-RateLimit-Remaining-Requests": "3",
        },
        OBSERVED_AT,
    )
    assert result.provider == "my-openai"
    assert result.observations[0].provider == "my-openai"


def test_project_token_dimension_is_supported():
    result = OpenAIRateLimitAdapter().observe(
        {
            "x-ratelimit-limit-project-tokens": "60000",
            "x-ratelimit-remaining-project-tokens": "57000",
            "x-ratelimit-reset-project-tokens": "3s",
        },
        OBSERVED_AT,
    )
    status = result.observations[0]
    assert (status.resource, status.limit, status.used) == (
        "project_tokens_per_window",
        60000,
        3000,
    )
    assert status.reset_at == OBSERVED_AT + timedelta(seconds=3)


def test_negative_remaining_preserves_over_limit_usage():
    result = OpenAIRateLimitAdapter().observe(
        {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "-2",
        },
        OBSERVED_AT,
    )
    status = result.observations[0]
    assert status.limit == 60
    assert status.used == 62
    assert status.overage == 2


def test_zero_limit_is_valid():
    result = OpenAIRateLimitAdapter().observe(
        {
            "x-ratelimit-limit-requests": "0",
            "x-ratelimit-remaining-requests": "0",
        },
        OBSERVED_AT,
    )
    assert result.observations[0].utilization == 0.0


def test_no_supported_headers_returns_normalized_error():
    with pytest.raises(AdapterError) as raised:
        OpenAIRateLimitAdapter().observe({"content-type": "application/json"}, OBSERVED_AT)
    assert raised.value.code == AdapterErrorCode.NO_QUOTA_DATA
    assert raised.value.provider == "openai"


def test_incomplete_dimension_is_not_silently_ignored():
    with pytest.raises(AdapterError) as raised:
        OpenAIRateLimitAdapter().observe(
            {"x-ratelimit-limit-requests": "60"}, OBSERVED_AT
        )
    assert raised.value.code == AdapterErrorCode.INCOMPLETE_QUOTA_DATA
    assert raised.value.resource == "requests_per_window"


@pytest.mark.parametrize(
    "headers",
    [
        {
            "x-ratelimit-limit-requests": "sixty",
            "x-ratelimit-remaining-requests": "10",
        },
        {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "61",
        },
    ],
)
def test_invalid_rate_values_return_normalized_error(headers):
    with pytest.raises(AdapterError) as raised:
        OpenAIRateLimitAdapter().observe(headers, OBSERVED_AT)
    assert raised.value.code == AdapterErrorCode.INVALID_HEADER


def test_invalid_reset_returns_normalized_error_without_raw_value():
    invalid_raw_value = "not-a-duration-test-sentinel"
    with pytest.raises(AdapterError) as raised:
        OpenAIRateLimitAdapter().observe(
            {
                "x-ratelimit-limit-requests": "60",
                "x-ratelimit-remaining-requests": "10",
                "x-ratelimit-reset-requests": invalid_raw_value,
            },
            OBSERVED_AT,
        )
    assert raised.value.code == AdapterErrorCode.INVALID_RESET
    assert invalid_raw_value not in str(raised.value)


def test_millisecond_and_fractional_resets_are_parsed():
    result = OpenAIRateLimitAdapter().observe(
        {
            "x-ratelimit-limit-requests": "10",
            "x-ratelimit-remaining-requests": "10",
            "x-ratelimit-reset-requests": "250ms",
        },
        OBSERVED_AT,
    )
    assert result.observations[0].reset_at == OBSERVED_AT + timedelta(milliseconds=250)


def test_naive_observation_time_is_rejected():
    with pytest.raises(AdapterError) as raised:
        OpenAIRateLimitAdapter().observe(
            {
                "x-ratelimit-limit-requests": "10",
                "x-ratelimit-remaining-requests": "5",
            },
            datetime(2025, 4, 5),
        )
    assert raised.value.code == AdapterErrorCode.INVALID_OBSERVED_AT


def test_reset_without_complete_dimension_is_rejected():
    with pytest.raises(AdapterError) as raised:
        OpenAIRateLimitAdapter().observe(
            {"x-ratelimit-reset-requests": "1s"}, OBSERVED_AT
        )
    assert raised.value.code == AdapterErrorCode.INCOMPLETE_QUOTA_DATA


def test_non_string_reset_is_a_normalized_error():
    with pytest.raises(AdapterError) as raised:
        OpenAIRateLimitAdapter().observe(
            {
                "x-ratelimit-limit-requests": "10",
                "x-ratelimit-remaining-requests": "5",
                "x-ratelimit-reset-requests": None,
            },
            OBSERVED_AT,
        )
    assert raised.value.code == AdapterErrorCode.INVALID_RESET
