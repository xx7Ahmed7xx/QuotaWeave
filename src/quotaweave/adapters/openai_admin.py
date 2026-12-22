"""Parser for OpenAI's documented project rate-limit administration response."""

import json
import time
from datetime import UTC, datetime
from urllib.parse import quote

from quotaweave.adapters.active import (
    ActiveCheckResult,
    CheckState,
    RetryPolicy,
    normalize_http_failure,
)
from quotaweave.adapters.http import HttpTransport, UrllibJsonTransport
from quotaweave.domain.evidence import (
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)

_LIMITS = (
    ("max_requests_per_1_minute", MeasurementKind.LIMIT, "requests", 60),
    ("max_tokens_per_1_minute", MeasurementKind.LIMIT, "tokens", 60),
    ("max_images_per_1_minute", MeasurementKind.LIMIT, "images", 60),
    ("max_audio_megabytes_per_1_minute", MeasurementKind.LIMIT, "megabytes", 60),
    ("batch_1_day_max_input_tokens", MeasurementKind.LIMIT, "tokens", 86400),
    ("max_requests_per_1_day", MeasurementKind.LIMIT, "requests", 86400),
)


class OpenAIProjectRateLimitAdapter:
    """Normalize project model limit configuration; it does not report live use.

    The documented endpoint is ``GET /v1/organization/projects/{project_id}/rate_limits``
    and requires an OpenAI organization admin credential. A transport and secret
    resolver must be supplied by a higher layer. This class only parses data.
    """

    provider = "openai"
    provenance_template = "https://api.openai.com/v1/organization/projects/{project_id}/rate_limits"

    def parse_response(
        self,
        payload: object,
        *,
        scope_id: str,
        profile_id: str | None,
        collected_at: datetime,
    ) -> ActiveCheckResult:
        if collected_at.utcoffset() is None:
            return ActiveCheckResult(
                self.provider, CheckState.INVALID_RESPONSE, reason="collection time must be aware"
            )
        if not scope_id.strip():
            return ActiveCheckResult(
                self.provider, CheckState.INVALID_RESPONSE, reason="project scope is required"
            )
        project_id = scope_id.removeprefix("project:")
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            return ActiveCheckResult(
                self.provider, CheckState.INVALID_RESPONSE, reason="response has no model data list"
            )

        evidence: list[Evidence] = []
        for item in payload["data"]:
            if not isinstance(item, dict) or not isinstance(item.get("model"), str):
                return ActiveCheckResult(
                    self.provider,
                    CheckState.INVALID_RESPONSE,
                    reason="response contains an invalid model rate-limit entry",
                )
            measurements: list[Measurement] = []
            for field, kind, unit, window_seconds in _LIMITS:
                if field not in item or item[field] is None:
                    continue
                value = item[field]
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    return ActiveCheckResult(
                        self.provider,
                        CheckState.INVALID_RESPONSE,
                        reason="response contains an invalid configured limit",
                    )
                measurements.append(
                    Measurement(
                        name=f"{item['model']}:{field}",
                        kind=kind,
                        unit=unit,
                        value=value,
                        window_seconds=window_seconds,
                    )
                )
            if measurements:
                evidence.append(
                    Evidence(
                        provider=self.provider,
                        resource=f"model:{item['model']}",
                        scope_id=f"project:{project_id}",
                        profile_id=profile_id,
                        kind=EvidenceKind.PROVIDER_REPORTED,
                        method=CollectionMethod.ACTIVE_API,
                        observed_at=collected_at,
                        collected_at=collected_at,
                        confidence=1.0,
                        measurements=tuple(measurements),
                        provenance=self.provenance_template.format(
                            project_id=quote(project_id, safe="")
                        ),
                    )
                )
        if not evidence:
            return ActiveCheckResult(
                self.provider,
                CheckState.UNSUPPORTED,
                reason="response contained no recognized configured quota limits",
            )
        return ActiveCheckResult(self.provider, CheckState.SUCCESS, tuple(evidence))


class OpenAIProjectRateLimitClient:
    """Explicit active GET client; the key is used only in the request header.

    No profile or credential is saved here. The SDK/application layer should
    resolve a user's explicit credential reference and pass it for this call.
    Transport errors are normalized and response bodies are never attached to
    failures. Tests should inject a fake transport and no live request is
    necessary for parser or retry contract coverage.
    """

    def __init__(
        self,
        *,
        transport: HttpTransport | None = None,
        parser: OpenAIProjectRateLimitAdapter | None = None,
        retry_policy: RetryPolicy | None = None,
        timeout: float = 10.0,
        sleep=time.sleep,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self._transport = transport if transport is not None else UrllibJsonTransport()
        self._parser = parser if parser is not None else OpenAIProjectRateLimitAdapter()
        self._retry_policy = retry_policy if retry_policy is not None else RetryPolicy()
        self._timeout = timeout
        self._sleep = sleep

    def check(
        self,
        project_id: str,
        admin_api_key: str,
        *,
        profile_id: str | None = None,
        collected_at: datetime | None = None,
    ) -> ActiveCheckResult:
        """Fetch configured project limits, with bounded transient retries."""
        if not project_id.strip():
            raise ValueError("project_id cannot be empty")
        if not admin_api_key:
            raise ValueError("admin credential cannot be empty")
        url = self._parser.provenance_template.format(project_id=quote(project_id, safe=""))
        for attempt in range(self._retry_policy.max_attempts):
            response = self._transport.get(
                url,
                headers={"Authorization": f"Bearer {admin_api_key}", "Accept": "application/json"},
                timeout=self._timeout,
            )
            if 200 <= response.status_code < 300:
                try:
                    payload = json.loads(response.body)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return ActiveCheckResult(
                        "openai", CheckState.INVALID_RESPONSE,
                        reason="provider returned invalid JSON",
                    )
                return self._parser.parse_response(
                    payload,
                    scope_id=f"project:{project_id}",
                    profile_id=profile_id,
                    collected_at=collected_at or datetime.now(UTC),
                )

            retry_header = next(
                (value for name, value in response.headers.items()
                 if name.casefold() == "retry-after"),
                None,
            )
            outcome = (
                normalize_http_failure("openai", response.status_code, retry_after=retry_header)
                if response.status_code >= 400
                else ActiveCheckResult(
                    "openai", CheckState.INVALID_RESPONSE,
                    reason="provider returned an unexpected HTTP status",
                )
            )
            if not self._retry_policy.should_retry(outcome.state):
                return outcome
            if attempt + 1 >= self._retry_policy.max_attempts:
                return outcome
            delay = self._retry_policy.delay_for(attempt + 1, outcome.retry_after)
            self._sleep(delay.total_seconds())
        raise AssertionError("retry loop exited without a result")
