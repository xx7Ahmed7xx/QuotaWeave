import asyncio
import importlib.util

import pytest

if importlib.util.find_spec("httpx") is None:
    pytest.skip("install the optional gateway extra to run gateway tests", allow_module_level=True)

import httpx

from quotaweave.domain.evidence import AssessmentState
from quotaweave.gateway import (
    GatewayExecutionError,
    GatewayTransformError,
    InferenceAttemptError,
    OpenAICompatibleAdapter,
    QuotaWeaveGateway,
)
from quotaweave.routing import RouteCandidate, plan_route


def candidate(name, priority=0):
    return RouteCandidate(name, "openai", name, AssessmentState.AVAILABLE, priority=priority)


def route(*candidates):
    return plan_route(list(candidates))


def adapter(handler, *, key=None):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatibleAdapter(
        "https://provider.example/v1", api_key=key, client=client
    ), client


@pytest.mark.asyncio
async def test_complete_applies_transforms_and_redacts_credentials_from_result():
    seen = []

    def handler(request):
        seen.append((request.headers.get("authorization"), request.read()))
        return httpx.Response(200, json={"choices": [], "marker": "ok"})

    backend, client = adapter(handler, key="dummy-inference-key")
    try:
        gateway = QuotaWeaveGateway(
            {"a": backend},
            request_transform=lambda data: {**data, "temperature": 0},
            response_transform=lambda data: {**data, "transformed": True},
        )
        result = await gateway.complete(route(candidate("a")), {"messages": []})
        assert result.candidate_id == "a"
        assert result.fallback_used is False
        assert result.response["transformed"] is True
        assert result.attempts[-1].outcome == "success"
        assert seen[0][0] == "Bearer dummy-inference-key"
        assert b'"temperature":0' in seen[0][1]
        assert "dummy-inference-key" not in repr(result)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_selected_candidate_resource_overrides_caller_model():
    seen = []
    backend, client = adapter(
        lambda request: (seen.append(request.read()) or httpx.Response(200, json={"ok": True}))
    )
    try:
        await QuotaWeaveGateway({"deployment-id": backend}).complete(
            route(
                RouteCandidate(
                    "deployment-id", "openai", "selected-model", AssessmentState.AVAILABLE
                )
            ),
            {"model": "caller-model", "messages": []},
        )
        assert b'"model":"selected-model"' in seen[0]
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_invalid_gateway_candidate_falls_back_and_reports_missing_adapter():
    backend, client = adapter(lambda _request: httpx.Response(200, json={"ok": True}))
    try:
        plan = route(
            RouteCandidate(
                "missing", "openai", "not-mapped", AssessmentState.AVAILABLE, priority=0
            ),
            RouteCandidate(
                "good", "openai", "good-model", AssessmentState.AVAILABLE, priority=1
            ),
        )
        assert [item.candidate_id for item in plan.ranked] == ["missing", "good"]
        result = await QuotaWeaveGateway({"good": backend}).complete(
            plan,
            {"model": "caller-model"},
        )
        assert result.candidate_id == "good"
        assert result.fallback_used
        assert result.attempts[0].outcome == "adapter_unavailable"
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_all_candidates_without_adapters_raise_with_each_diagnostic():
    plan = route(
        RouteCandidate(
            "missing-a", "openai", "model-a", AssessmentState.AVAILABLE, priority=0
        ),
        RouteCandidate(
            "missing-b", "openai", "model-b", AssessmentState.AVAILABLE, priority=1
        ),
    )
    with pytest.raises(GatewayExecutionError) as raised:
        await QuotaWeaveGateway({}).complete(plan, {"messages": []})

    assert [(item.candidate_id, item.attempt, item.outcome) for item in raised.value.attempts] == [
        ("missing-a", 0, "adapter_unavailable"),
        ("missing-b", 0, "adapter_unavailable"),
    ]


@pytest.mark.asyncio
async def test_transient_status_retries_then_succeeds():
    calls = 0

    def handler(_request):
        nonlocal calls
        calls += 1
        return httpx.Response(503 if calls == 1 else 200, json={"ok": True})

    backend, client = adapter(handler)
    try:
        result = await QuotaWeaveGateway({"a": backend}, max_retries=1).complete(
            route(candidate("a")), {}
        )
        assert calls == 2
        assert [item.outcome for item in result.attempts] == ["http_503", "success"]
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_openai_compatible_adapter_streams_response_bytes():
    backend, client = adapter(
        lambda request: httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b"data: first\n\ndata: second\n\n",
        )
    )
    try:
        chunks = [chunk async for chunk in backend.stream(candidate("a"), {"messages": []})]
        assert b"".join(chunks) == b"data: first\n\ndata: second\n\n"
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_auth_failure_falls_back_without_retrying_same_candidate():
    calls = {"first": 0, "second": 0}

    def first_handler(_request):
        calls["first"] += 1
        return httpx.Response(401, text="provider detail must not escape")

    def second_handler(_request):
        calls["second"] += 1
        return httpx.Response(200, json={"ok": True})

    first, first_client = adapter(first_handler)
    second, second_client = adapter(second_handler)
    try:
        result = await QuotaWeaveGateway(
            {"first": first, "second": second}, max_retries=3
        ).complete(route(candidate("first"), candidate("second", priority=1)), {})
        assert result.candidate_id == "second"
        assert result.fallback_used
        assert calls == {"first": 1, "second": 1}
        assert result.attempts[0].outcome == "http_401"
        assert "provider detail" not in repr(result)
    finally:
        await first_client.aclose()
        await second_client.aclose()


@pytest.mark.asyncio
async def test_timeout_retries_boundedly_then_uses_next_route():
    calls = 0

    def failing(_request):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("private transport details")

    failed, failed_client = adapter(failing)
    good, good_client = adapter(lambda _request: httpx.Response(200, json={"ok": True}))
    try:
        result = await QuotaWeaveGateway(
            {"first": failed, "second": good}, max_retries=2
        ).complete(route(candidate("first"), candidate("second", priority=1)), {})
        assert calls == 3
        assert result.candidate_id == "second"
        assert [item.outcome for item in result.attempts] == [
            "timeout", "timeout", "timeout", "success"
        ]
    finally:
        await failed_client.aclose()
        await good_client.aclose()


@pytest.mark.asyncio
async def test_streaming_yields_bytes_and_closes_on_cancellation():
    class StreamingAdapter:
        closed = False

        async def complete(self, _candidate, _payload):
            return {}

        async def stream(self, _candidate, _payload):
            try:
                yield b"event: chunk\n\n"
                await asyncio.Event().wait()
            finally:
                self.closed = True

    backend = StreamingAdapter()
    stream = QuotaWeaveGateway({"a": backend}).stream(route(candidate("a")), {})
    assert await anext(stream) == b"event: chunk\n\n"
    await stream.aclose()
    assert backend.closed


@pytest.mark.asyncio
async def test_stream_retries_only_before_output_and_never_splices_after_output():
    class BeforeOutputFailure:
        async def complete(self, _candidate, _payload):
            return {}

        async def stream(self, _candidate, _payload):
            raise InferenceAttemptError("timeout", retryable=True)
            yield b""  # pragma: no cover

    class FallbackAdapter:
        async def complete(self, _candidate, _payload):
            return {}

        async def stream(self, _candidate, _payload):
            yield b"fallback"

    gateway = QuotaWeaveGateway(
        {"first": BeforeOutputFailure(), "second": FallbackAdapter()}, max_retries=0
    )
    assert [chunk async for chunk in gateway.stream(
        route(candidate("first"), candidate("second", priority=1)), {}
    )] == [b"fallback"]

    class AfterOutputFailure(FallbackAdapter):
        async def stream(self, _candidate, _payload):
            yield b"partial"
            raise RuntimeError("private failure detail")

    stream = QuotaWeaveGateway(
        {"first": AfterOutputFailure(), "second": FallbackAdapter()}, max_retries=1
    ).stream(route(candidate("first"), candidate("second", priority=1)), {})
    assert await anext(stream) == b"partial"
    with pytest.raises(GatewayExecutionError) as error:
        await anext(stream)
    assert "private failure detail" not in str(error.value)


@pytest.mark.asyncio
async def test_stream_cleanup_failure_is_redacted():
    class BadCleanupIterator:
        def __aiter__(self):
            return self

        async def __anext__(self):
            raise InferenceAttemptError("transport_error", retryable=True)

        async def aclose(self):
            raise RuntimeError("private credential detail")

    class BadCleanupAdapter:
        async def complete(self, _candidate, _payload):
            return {}

        def stream(self, _candidate, _payload):
            return BadCleanupIterator()

    with pytest.raises(GatewayExecutionError) as error:
        _ = [
            chunk
            async for chunk in QuotaWeaveGateway(
                {"a": BadCleanupAdapter()}, max_retries=0
            ).stream(route(candidate("a")), {})
        ]
    assert "private credential detail" not in str(error.value)


def test_url_policy_invalid_plan_retry_bounds_and_transform_errors():
    with pytest.raises(ValueError, match="HTTPS"):
        OpenAICompatibleAdapter("http://provider.example/v1")
    with pytest.raises(ValueError, match="userinfo"):
        OpenAICompatibleAdapter("https://user:password@provider.example/v1")
    with pytest.raises(ValueError, match="between 0 and 10"):
        QuotaWeaveGateway({}, max_retries=11)
    with pytest.raises(ValueError, match="unsupported inference error code"):
        InferenceAttemptError("private credential value")

    gateway = QuotaWeaveGateway(
        {"a": object()}, request_transform=lambda _data: (_ for _ in ()).throw(
            ValueError("private transform details")
        )
    )
    with pytest.raises(GatewayTransformError) as error:
        asyncio.run(gateway.complete(route(candidate("a")), {}))
    assert "private transform details" not in str(error.value)


@pytest.mark.asyncio
async def test_exhausted_route_plan_has_no_execution_fallback():
    plan = route(
        RouteCandidate("a", "openai", "a", AssessmentState.EXHAUSTED)
    )
    with pytest.raises(GatewayExecutionError):
        await QuotaWeaveGateway({}).complete(plan, {})
