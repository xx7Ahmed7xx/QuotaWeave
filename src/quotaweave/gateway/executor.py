"""Optional async inference execution consuming provider-independent route plans."""

import asyncio
import math
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from quotaweave.routing import RouteCandidate, RoutePlan

JsonObject = Mapping[str, object]
Transform = Callable[[JsonObject], JsonObject]


class InferenceAttemptError(RuntimeError):
    """Safe adapter failure classification without provider response contents."""

    def __init__(self, code: str, *, retryable: bool = False) -> None:
        if not isinstance(code, str) or not (
            code
            in {
                "timeout",
                "transport_error",
                "invalid_json_response",
                "invalid_response_shape",
                "invalid_stream_chunk",
            }
            or (
                len(code) == 8
                and code.startswith("http_")
                and code[5:].isascii()
                and code[5:].isdigit()
                and 100 <= int(code[5:]) <= 599
            )
        ):
            raise ValueError("unsupported inference error code")
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class GatewayExecutionError(RuntimeError):
    """All route candidates failed; contains attempt metadata but no raw errors."""

    def __init__(self, attempts: tuple["GatewayAttempt", ...]) -> None:
        self.attempts = attempts
        super().__init__("inference could not be completed by any eligible route")


class GatewayTransformError(RuntimeError):
    """A caller-supplied request or response transform failed safely."""


@dataclass(frozen=True, slots=True)
class GatewayAttempt:
    """One candidate execution attempt with a bounded safe outcome code."""

    candidate_id: str
    attempt: int
    outcome: str


@dataclass(frozen=True, slots=True)
class GatewayResponse:
    """Successful execution; fallback means a non-selected candidate succeeded."""

    candidate_id: str
    response: JsonObject
    attempts: tuple[GatewayAttempt, ...]
    fallback_used: bool


class InferenceAdapter(Protocol):
    """Execution port implemented by optional provider or local-runtime adapters."""

    async def complete(self, candidate: RouteCandidate, payload: JsonObject) -> JsonObject:
        """Run one non-streaming inference request."""

    def stream(self, candidate: RouteCandidate, payload: JsonObject) -> AsyncIterator[bytes]:
        """Stream raw response bytes for one inference request."""


class OpenAICompatibleAdapter:
    """OpenAI-compatible chat-completion adapter for HTTPS or loopback runtimes.

    Credential values are passed directly by the caller and retained in this
    process only. They are never written to storage or included in failures.
    HTTP is permitted only for loopback hosts; remote endpoints require HTTPS.
    """

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("base_url must be an HTTP(S) URL with a hostname")
        if (
            parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("base_url cannot contain userinfo, query, or fragment")
        host = parsed.hostname.casefold()
        if parsed.scheme == "http" and host not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("non-loopback inference endpoints require HTTPS")
        if api_key is not None and not api_key.strip():
            raise ValueError("api_key cannot be blank")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._timeout = timeout_seconds
        self._client = client if client is not None else httpx.AsyncClient()
        self._owns_client = client is None

    async def complete(self, candidate: RouteCandidate, payload: JsonObject) -> JsonObject:
        """POST a JSON request and return the provider-compatible response object."""
        body = {**payload, "model": candidate.resource}
        try:
            response = await self._client.post(
                self._url,
                json=body,
                headers=self._headers,
                timeout=self._timeout,
            )
        except httpx.TimeoutException:
            raise InferenceAttemptError("timeout", retryable=True) from None
        except httpx.TransportError:
            raise InferenceAttemptError("transport_error", retryable=True) from None
        if response.status_code >= 400:
            status = response.status_code
            await response.aclose()
            raise InferenceAttemptError(
                f"http_{status}", retryable=status == 429 or status >= 500
            )
        try:
            result = response.json()
        except (ValueError, TypeError):
            raise InferenceAttemptError("invalid_json_response") from None
        finally:
            await response.aclose()
        if not isinstance(result, dict):
            raise InferenceAttemptError("invalid_response_shape")
        return result

    async def stream(self, candidate: RouteCandidate, payload: JsonObject) -> AsyncIterator[bytes]:
        """Yield provider response bytes; cancellation closes the HTTP stream."""
        body = {**payload, "model": candidate.resource, "stream": True}
        try:
            async with self._client.stream(
                "POST",
                self._url,
                json=body,
                headers=self._headers,
                timeout=self._timeout,
            ) as response:
                if response.status_code >= 400:
                    status = response.status_code
                    raise InferenceAttemptError(
                        f"http_{status}", retryable=status == 429 or status >= 500
                    )
                async for chunk in response.aiter_bytes():
                    if chunk:
                        yield chunk
        except httpx.TimeoutException:
            raise InferenceAttemptError("timeout", retryable=True) from None
        except httpx.TransportError:
            raise InferenceAttemptError("transport_error", retryable=True) from None

    async def aclose(self) -> None:
        """Close an internally created HTTP client; injected clients remain caller-owned."""
        if self._owns_client:
            await self._client.aclose()


class QuotaWeaveGateway:
    """Execute route-plan candidates with bounded retries and ordered fallback.

    This executor is independent of the QuotaWeave core and is intended to be
    imported from the optional ``quotaweave.gateway`` package. It trusts the
    supplied route snapshot; it does not reserve provider capacity.
    """

    def __init__(
        self,
        adapters: Mapping[str, InferenceAdapter],
        *,
        max_retries: int = 1,
        request_transform: Transform | None = None,
        response_transform: Transform | None = None,
    ) -> None:
        if not 0 <= max_retries <= 10:
            raise ValueError("max_retries must be between 0 and 10")
        self._adapters = dict(adapters)
        self._max_retries = max_retries
        self._request_transform = request_transform
        self._response_transform = response_transform

    async def complete(self, plan: RoutePlan, payload: JsonObject) -> GatewayResponse:
        """Execute a non-stream request, retry transient errors, then fall back."""
        prepared = _transform(self._request_transform, payload, "request")
        attempts: list[GatewayAttempt] = []
        selected_candidate_id = (
            plan.selected.candidate_id if plan.selected is not None else None
        )
        for candidate in plan.ranked:
            adapter = self._adapters.get(candidate.candidate_id)
            if adapter is None:
                attempts.append(GatewayAttempt(candidate.candidate_id, 0, "adapter_unavailable"))
                continue
            for attempt_number in range(1, self._max_retries + 2):
                try:
                    result = await adapter.complete(candidate, prepared)
                except InferenceAttemptError as error:
                    attempts.append(
                        GatewayAttempt(candidate.candidate_id, attempt_number, error.code)
                    )
                    if error.retryable and attempt_number <= self._max_retries:
                        continue
                    break
                except Exception:
                    attempts.append(
                        GatewayAttempt(
                            candidate.candidate_id,
                            attempt_number,
                            "adapter_error",
                        )
                    )
                    break
                transformed = _transform(self._response_transform, result, "response")
                attempts.append(GatewayAttempt(candidate.candidate_id, attempt_number, "success"))
                return GatewayResponse(
                    candidate.candidate_id,
                    transformed,
                    tuple(attempts),
                    candidate.candidate_id != selected_candidate_id,
                )
        raise GatewayExecutionError(tuple(attempts)) from None

    async def stream(self, plan: RoutePlan, payload: JsonObject) -> AsyncIterator[bytes]:
        """Stream from first successful route; never retry after yielding bytes.

        Failures before the first chunk may retry/fallback. Once any bytes have
        reached the caller, errors propagate as a safe ``GatewayExecutionError``
        and the gateway does not replay a request or splice a fallback stream.
        Cancelling the generator closes the active adapter stream.
        """
        prepared = _transform(self._request_transform, payload, "request")
        attempts: list[GatewayAttempt] = []
        for candidate_index, candidate in enumerate(plan.ranked):
            adapter = self._adapters.get(candidate.candidate_id)
            if adapter is None:
                attempts.append(GatewayAttempt(candidate.candidate_id, 0, "adapter_unavailable"))
                continue
            for attempt_number in range(1, self._max_retries + 2):
                iterator = adapter.stream(candidate, prepared)
                emitted = False
                try:
                    async for chunk in iterator:
                        if not isinstance(chunk, bytes):
                            raise InferenceAttemptError("invalid_stream_chunk")
                        if chunk:
                            emitted = True
                            yield chunk
                    attempts.append(
                        GatewayAttempt(candidate.candidate_id, attempt_number, "success")
                    )
                    return
                except InferenceAttemptError as error:
                    attempts.append(
                        GatewayAttempt(candidate.candidate_id, attempt_number, error.code)
                    )
                    if emitted or not error.retryable:
                        raise GatewayExecutionError(tuple(attempts)) from None
                except asyncio.CancelledError:
                    raise
                except Exception:
                    attempts.append(
                        GatewayAttempt(
                            candidate.candidate_id,
                            attempt_number,
                            "adapter_error",
                        )
                    )
                    if emitted:
                        raise GatewayExecutionError(tuple(attempts)) from None
                    break
                finally:
                    close = getattr(iterator, "aclose", None)
                    if close is not None:
                        try:
                            await close()
                        except Exception:
                            pass
        raise GatewayExecutionError(tuple(attempts)) from None


def _transform(transform: Transform | None, payload: JsonObject, label: str) -> JsonObject:
    if transform is None:
        return dict(payload)
    try:
        result = transform(dict(payload))
    except Exception:
        raise GatewayTransformError(f"{label} transformation failed") from None
    if not isinstance(result, Mapping):
        raise GatewayTransformError(f"{label} transformation returned an invalid object")
    return dict(result)
