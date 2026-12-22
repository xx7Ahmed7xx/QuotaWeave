import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from urllib.error import HTTPError

import pytest

from quotaweave.adapters import (
    ActiveProviderAdapter,
    CheckState,
    OpenAIProjectRateLimitAdapter,
    OpenAIProjectRateLimitClient,
    OpenAIResponseEvidenceAdapter,
    PassiveObservationAdapter,
    PublishedPolicyEvidenceAdapter,
    RetryPolicy,
    normalize_http_failure,
)
from quotaweave.adapters import http as http_module
from quotaweave.adapters.http import JsonHttpResponse
from quotaweave.domain.evidence import (
    AssessmentState,
    EvidenceKind,
    Measurement,
    MeasurementKind,
    assess_evidence,
)


@pytest.mark.parametrize(
    ("source_url", "redirect_url"),
    [
        ("https://provider.example/rate", "https://provider.example/new-rate"),
        ("https://provider.example/rate", "https://attacker.example/collect"),
    ],
)
def test_urllib_transport_rejects_same_and_cross_origin_redirects(
    monkeypatch, source_url, redirect_url
):
    captured = {}

    class FakeOpener:
        def open(self, request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            handler = captured["handler"]
            redirected = handler.redirect_request(
                request, BytesIO(b""), 302, "Found", {}, redirect_url
            )
            assert redirected is None
            raise HTTPError(source_url, 302, "redirect rejected", {}, BytesIO(b""))

    def fake_build_opener(handler):
        captured["handler"] = handler
        return FakeOpener()

    monkeypatch.setattr(http_module, "build_opener", fake_build_opener)
    response = http_module.UrllibJsonTransport().get(
        source_url, headers={"Authorization": "Bearer test-only-placeholder"}, timeout=1
    )
    assert response.status_code == 302
    assert captured["request"].get_header("Authorization") == "Bearer test-only-placeholder"
    assert captured["timeout"] == 1


def test_openai_admin_adapter_parses_configured_limits_without_usage():
    adapter: ActiveProviderAdapter = OpenAIProjectRateLimitAdapter()
    result = adapter.parse_response(
        {
            "data": [
                {
                    "model": "gpt-test",
                    "max_requests_per_1_minute": 120,
                    "max_tokens_per_1_minute": 30000,
                }
            ]
        },
        scope_id="project:proj-test",
        profile_id="work",
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert result.state == CheckState.SUCCESS
    evidence = result.evidence[0]
    assert evidence.kind == EvidenceKind.PROVIDER_REPORTED
    assert evidence.scope_id == "project:proj-test"
    assert evidence.profile_id == "work"
    assert [item.kind for item in evidence.measurements] == [
        MeasurementKind.LIMIT,
        MeasurementKind.LIMIT,
    ]
    assert all(item.value is not None for item in evidence.measurements)
    assert not any(item.name.endswith(":used") for item in evidence.measurements)
    assert "admin" not in evidence.provenance


def test_openai_admin_adapter_preserves_documented_daily_windows():
    result = OpenAIProjectRateLimitAdapter().parse_response(
        {
            "data": [
                {
                    "model": "gpt-test",
                    "batch_1_day_max_input_tokens": 500_000,
                    "max_requests_per_1_day": 2_000,
                    "max_requests_per_1_minute": 60,
                }
            ]
        },
        scope_id="project:proj-test",
        profile_id="work",
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert result.state == CheckState.SUCCESS
    windows = {item.name: item.window_seconds for item in result.evidence[0].measurements}
    assert windows["gpt-test:batch_1_day_max_input_tokens"] == 86_400
    assert windows["gpt-test:max_requests_per_1_day"] == 86_400
    assert windows["gpt-test:max_requests_per_1_minute"] == 60
    assert all(item.kind == MeasurementKind.LIMIT for item in result.evidence[0].measurements)


def test_openai_client_preserves_falsey_injected_transport():
    class FalseyTransport:
        called = False

        def __bool__(self):
            return False

        def get(self, _url, *, headers, timeout):
            self.called = True
            assert headers["Authorization"] == "Bearer mocked-only"
            assert timeout > 0
            return JsonHttpResponse(
                200, {}, b'{"data":[{"model":"gpt-test","max_requests_per_1_minute":60}]}'
            )

    transport = FalseyTransport()
    result = OpenAIProjectRateLimitClient(transport=transport).check(
        "project-test", "mocked-only"
    )
    assert transport.called
    assert result.state == CheckState.SUCCESS


@pytest.mark.parametrize("payload", [None, {}, {"data": [{"model": 4}]}])
def test_openai_admin_adapter_reports_malformed_response_safely(payload):
    result = OpenAIProjectRateLimitAdapter().parse_response(
        payload,
        scope_id="project:proj-test",
        profile_id=None,
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert result.state == CheckState.INVALID_RESPONSE
    assert "secret" not in result.reason


def test_openai_admin_adapter_reports_unknown_limit_schema_as_unsupported():
    result = OpenAIProjectRateLimitAdapter().parse_response(
        {"data": [{"model": "new-model", "new_limit_field": 9}]},
        scope_id="project:proj-test",
        profile_id=None,
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert result.state == CheckState.UNSUPPORTED


def test_openai_admin_adapter_rejects_invalid_limit_value():
    result = OpenAIProjectRateLimitAdapter().parse_response(
        {"data": [{"model": "gpt-test", "max_requests_per_1_minute": -1}]},
        scope_id="project:proj-test",
        profile_id=None,
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert result.state == CheckState.INVALID_RESPONSE


def test_retry_policy_is_bounded_honors_retry_after_and_skips_auth_failures():
    policy = RetryPolicy(max_attempts=3, base_delay=timedelta(seconds=1))
    assert policy.delay_for(1) == timedelta(seconds=1)
    assert policy.delay_for(2, timedelta(seconds=10)) == timedelta(seconds=10)
    assert policy.delay_for(2, timedelta(seconds=60)) == timedelta(seconds=30)
    assert policy.should_retry(CheckState.TEMPORARILY_UNAVAILABLE)
    assert not policy.should_retry(CheckState.AUTH_FAILURE)
    with pytest.raises(ValueError):
        policy.delay_for(3)


def test_openai_response_evidence_adapter_keeps_scope_and_source():
    adapter: PassiveObservationAdapter = OpenAIResponseEvidenceAdapter()
    result = adapter.observe_evidence(
        {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "47",
            "x-ratelimit-reset-requests": "1m",
        },
        datetime(2025, 1, 1, tzinfo=UTC),
        scope_id="project:abc",
        profile_id="work",
        provenance="https://api.openai.com/v1/chat/completions",
    )
    assert len(result) == 1
    assert result[0].scope_id == "project:abc"
    assert result[0].profile_id == "work"
    assert result[0].provenance == "https://api.openai.com/v1/chat/completions"
    assert result[0].method.value == "response_header"
    assert result[0].measurements[0].value == 60
    assert result[0].measurements[1].value == 13
    assert result[0].measurements[0].reset_at == datetime(2025, 1, 1, 0, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (401, CheckState.AUTH_FAILURE),
        (403, CheckState.AUTH_FAILURE),
        (404, CheckState.UNSUPPORTED),
        (429, CheckState.TEMPORARILY_UNAVAILABLE),
        (503, CheckState.TEMPORARILY_UNAVAILABLE),
        (400, CheckState.INVALID_RESPONSE),
    ],
)
def test_http_failures_map_to_safe_typed_states(status_code, expected):
    result = normalize_http_failure("openai", status_code, retry_after="9")
    assert result.state == expected
    expected_delay = timedelta(seconds=9) if status_code in (429, 503) else None
    assert result.retry_after == expected_delay


def test_retry_after_supports_http_dates_and_ignores_malformed_values():
    now = datetime(2025, 1, 1, tzinfo=UTC)
    result = normalize_http_failure(
        "openai", 429, retry_after="Wed, 01 Jan 2025 00:00:20 GMT", now=now
    )
    assert result.retry_after == timedelta(seconds=20)
    malformed = normalize_http_failure("openai", 429, retry_after="not a date", now=now)
    assert malformed.retry_after is None


class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, *, headers, timeout):
        self.calls.append((url, headers, timeout))
        return self.responses.pop(0)


def test_openai_active_client_uses_explicit_credential_and_returns_evidence():
    transport = FakeTransport(
        JsonHttpResponse(
            200,
            {},
            json.dumps(
                {"data": [{"model": "gpt-test", "max_requests_per_1_minute": 60}]}
            ).encode(),
        )
    )
    client = OpenAIProjectRateLimitClient(transport=transport)
    result = client.check(
        "proj-test",
        "secret-sentinel",
        profile_id="work",
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert result.state == CheckState.SUCCESS
    assert result.evidence[0].scope_id == "project:proj-test"
    assert transport.calls[0][1]["Authorization"] == "Bearer secret-sentinel"
    assert "secret-sentinel" not in result.reason
    assert "secret-sentinel" not in result.evidence[0].provenance


def test_openai_active_client_retries_throttle_with_server_delay():
    transport = FakeTransport(
        JsonHttpResponse(429, {"Retry-After": "2"}, b"private response text"),
        JsonHttpResponse(
            200,
            {},
            b'{"data":[{"model":"gpt-test","max_requests_per_1_minute":60}]}',
        ),
    )
    delays = []
    client = OpenAIProjectRateLimitClient(
        transport=transport,
        retry_policy=RetryPolicy(max_attempts=2),
        sleep=delays.append,
    )
    result = client.check("p", "secret", collected_at=datetime(2025, 1, 1, tzinfo=UTC))
    assert result.state == CheckState.SUCCESS
    assert delays == [2]
    assert len(transport.calls) == 2


def test_openai_active_client_retries_service_outage_then_succeeds():
    transport = FakeTransport(
        JsonHttpResponse(503, {}, b"untrusted outage body"),
        JsonHttpResponse(
            200,
            {},
            b'{"data":[{"model":"gpt-test","max_requests_per_1_minute":60}]}',
        ),
    )
    delays = []
    client = OpenAIProjectRateLimitClient(
        transport=transport,
        retry_policy=RetryPolicy(max_attempts=2),
        sleep=delays.append,
    )
    result = client.check("p", "secret", collected_at=datetime(2025, 1, 1, tzinfo=UTC))
    assert result.state == CheckState.SUCCESS
    assert delays == [1]


def test_openai_active_client_does_not_retry_auth_or_expose_response_body():
    sentinel = "response-body-sentinel"
    transport = FakeTransport(JsonHttpResponse(401, {}, sentinel.encode()))
    client = OpenAIProjectRateLimitClient(transport=transport, sleep=lambda _: None)
    result = client.check("p", "secret")
    assert result.state == CheckState.AUTH_FAILURE
    assert len(transport.calls) == 1
    assert sentinel not in result.reason


def test_published_policy_adapter_keeps_policy_distinct_from_live_quota():
    evidence = PublishedPolicyEvidenceAdapter().create(
        provider="example",
        resource="model:x",
        scope_id="account:one",
        measurements=(Measurement("monthly", MeasurementKind.LIMIT, "requests", 1000),),
        provenance="https://provider.example/docs/limits",
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assessment = assess_evidence(
        [evidence], now=datetime(2025, 1, 1, tzinfo=UTC), max_age=timedelta(days=10)
    )
    assert evidence.kind == EvidenceKind.PUBLISHED_POLICY
    assert assessment.state == AssessmentState.UNKNOWN
    assert "published policy" in assessment.reason
